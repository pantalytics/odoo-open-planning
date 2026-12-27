// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { browser } from "@web/core/browser/browser";
import {
    deserializeDate,
    deserializeDateTime,
    serializeDate,
    serializeDateTime,
} from "@web/core/l10n/dates";
import { localization } from "@web/core/l10n/localization";
import { is24HourFormat } from "@web/core/l10n/time";
import { _t } from "@web/core/l10n/translation";
import { evaluate } from "@web/core/py_js/py";
import { user } from "@web/core/user";
import { Mutex } from "@web/core/utils/concurrency";
import { Model } from "@web/model/model";
import { getColumns, getExtent, getGrid, getPeriod, HOUR, share, stack, toPosition, weekNumber } from "./pan_gantt_scales";

const { DateTime } = luxon;

export const BAR_HEIGHT = 26;
export const ROW_PADDING = 5;
export const MARK_HEIGHT = 20;

const isDate = (field) => ["date", "datetime"].includes(field?.type);
export const isToMany = (field) => ["many2many", "one2many"].includes(field?.type);

/**
 * @typedef {Object} GanttRecord what the server sent, and its start and stop in milliseconds
 * @typedef {Object} GanttRow a line: a group with rows under it (isGroup), or a row that holds bars
 */
/** What the view shows: reads a period, and makes rows, bars, lines and totals of it. */
export class PanGanttData extends Model {
    setup(params) {
        this.meta = { ...params };
        // Not the one of the component: a move that was still to be saved when somebody left would be lost with it.
        this.orm = this.env.services.orm;
        this.reads = 0;
        this.asked = {};
        this.saving = new Mutex();
        this.closed = new Set();
        this.records = new Map();
        this.server = { rows: null, info: {}, count: 0 };
        this.rows = [];
        this.links = [];
        this.marks = [];
        this.totals = [];
        this.highlight = new Set();
        this.selection = { ids: new Set(), cells: new Map() };
        const [scale, ...days] = (browser.localStorage.getItem(this.storageKey) || "").split("/");
        const range = days.map((day) => DateTime.fromISO(day));
        const isKnown = params.scales.includes(scale) && (scale !== "period" || (range.length === 2 && range.every((day) => day.isValid)));
        this.scale = params.state?.scale || (isKnown ? scale : params.scale);
        this.range = params.state?.range || (isKnown && scale === "period" ? range : null);
        this.date = params.state?.date || null;
        // Whether somebody went to it, so that it is kept: a timeline that just opened shows today, whenever that is.
        this.isVisited = Boolean(this.date);
    }

    get storageKey() {
        return `pan_gantt.scale.${this.meta.resModel}.${this.env.config?.viewId || 0}`;
    }

    /** The scale, range and date the user asked for last, also while they are being read. */
    get next() {
        const { scale, range, date } = this;
        return { scale, range, date, ...this.asked };
    }

    /**
     * Reads what is asked on top of what was asked before and is not there yet. The last read is the one that is
     * shown; one that was overtaken is done when the last one is.
     */
    load(params = {}) {
        this.loading = this.read(params);
        return this.loading;
    }

    /**
     * @param {Object} params what changed: domain, context, groupBy from the search, or scale and date from the view
     * @param {number[]} [params.highlight] ids to put in the light until the next load
     */
    async read(params) {
        for (const key of ["domain", "context", "groupBy"]) {
            if (key in params) {
                this.meta[key] = params[key];
            }
        }
        const { fields, context } = this.meta;
        if (!this.date) {
            const { initial_date } = context || {};
            this.date = initial_date ? deserializeDateTime(initial_date) : DateTime.local();
            if (initial_date && this.scale === "period") {
                // The days kept from last time are of something else.
                this.scale = this.meta.scale;
                this.range = null;
            }
        }
        for (const key of ["scale", "range", "date"]) {
            if (params[key]) {
                this.asked[key] = params[key];
            }
        }
        const { scale, range, date } = this.next;
        const asked = (this.meta.groupBy || [])
            .map((name) => name.split(":")[0])
            .filter((name) => fields[name] && !isDate(fields[name]));
        const groupBy = asked.length ? asked : this.meta.defaultGroupBy.filter((name) => fields[name]);
        const period = getPeriod(scale, date, this.meta.weekStart, range);
        const number = ++this.reads;
        const isLast = () => number === this.reads;
        let data;
        try {
            data = await this.fetch(period, groupBy);
        } catch (error) {
            if (isLast()) {
                this.asked = {};
                throw error;
            }
        }
        if (!isLast()) {
            // Whoever asked for the last one hears when it fails.
            return this.loading.catch(() => {});
        }
        const isChosen = Boolean(this.asked.scale);
        if (this.asked.date || this.asked.range) {
            const now = DateTime.local();
            this.isVisited = Boolean(context?.initial_date) || now < period.start || now >= period.stop;
        }
        this.asked = {};
        // How it is drawn: a period from one day to another as the scale that fits.
        const grid = getGrid(scale, period);
        Object.assign(this, { scale, range, date, period, grid, groupBy, server: data });
        if (isChosen) {
            const days = scale === "period" ? range.map((day) => day.toISODate()) : [];
            browser.localStorage.setItem(this.storageKey, [scale, ...days].join("/"));
        }
        this.columns = getColumns(grid, period);
        if (scale === "quarter") {
            for (const column of this.columns) {
                column.subtitle = _t("W%s", weekNumber(column.date));
            }
        }
        this.records = new Map(data.records.map((raw) => [raw.id, this.makeRecord(raw)]));
        this.select();
        this.highlight = new Set((params.highlight || []).filter((id) => this.records.has(id)));
        this.build();
        this.notify();
    }

    fetch({ start, stop }, groupBy) {
        const { fieldNames, dateStart, dateStop, limit, resModel, domain, context } = this.meta;
        const names = [...new Set([...fieldNames, dateStart, dateStop, ...groupBy])];
        return this.orm.call(
            resModel,
            "pan_gantt_load",
            [
                domain || [],
                names,
                dateStart,
                dateStop,
                groupBy,
                {
                    start: serializeDateTime(start),
                    stop: serializeDateTime(stop),
                    first_day: serializeDate(start),
                    last_day: serializeDate(stop.minus({ days: 1 })),
                },
            ],
            { context, ...(limit ? { limit } : {}) }
        );
    }

    // --------------------------------------------------------------------------------------------- records

    toMillis(name, value) {
        if (this.meta.fields[name].type === "date") {
            // A last day counts whole.
            const date = deserializeDate(value);
            return (name === this.meta.dateStop ? date.plus({ days: 1 }) : date).toMillis();
        }
        // "2026-12-26 08:00:00" in UTC. Thousands of them: faster by hand than by a date library.
        const [y, m, d, h, i, s] = value.split(/[- :]/);
        return Date.UTC(y, m - 1, d, h, i, s);
    }

    fromMillis(name, ms) {
        const date = DateTime.fromMillis(ms);
        if (this.meta.fields[name].type === "date") {
            return serializeDate(name === this.meta.dateStop ? date.minus({ milliseconds: 1 }) : date);
        }
        return serializeDateTime(date);
    }

    makeRecord(raw) {
        const { dateStart, dateStop } = this.meta;
        const start = this.toMillis(dateStart, raw[dateStart]);
        return { id: raw.id, raw, start, stop: Math.max(start, this.toMillis(dateStop, raw[dateStop])) };
    }

    is(expression, record) {
        return Boolean(expression && evaluate(expression, { ...user.evalContext, ...record.raw }));
    }

    canMove(record) {
        return this.meta.canEdit && !this.is(this.meta.readonly, record);
    }

    canResize(record) {
        const { dateStop, fields, fixedLength } = this.meta;
        return this.canMove(record) && !fields[dateStop].readonly && !this.is(fixedLength, record);
    }

    /** Whether an empty spot can be filled: with a new record, or with one that has no time yet. */
    get canFill() {
        return this.meta.canCreate || this.canPlan;
    }

    get canPlan() {
        return Boolean(this.meta.plan && this.meta.canEdit);
    }

    /** A color field that is a many2one gives every value a color of its own. */
    getColor(record) {
        const value = record.raw[this.meta.color];
        const number = Array.isArray(value) ? (value[0] % 11) + 1 : value || 0;
        return Math.abs(number) % 12;
    }

    getLabel(record, row) {
        const taken = new Set(row.path.map(({ name }) => name));
        const parts = this.meta.label
            .filter((name) => !taken.has(name))
            .map((name) => this.formatValue(name, record.raw[name]))
            .filter(Boolean);
        // A name made of what the row says already says nothing more.
        return parts.join(" · ") || (taken.size && this.meta.label.some((name) => taken.has(name)) ? "" : record.raw.display_name || "");
    }

    formatValue(name, value) {
        const field = this.meta.fields[name];
        if (value === false || value === undefined || value === null) {
            return "";
        }
        if (field.type === "many2one") {
            return value[1];
        }
        if (field.type === "selection") {
            return field.selection.find(([key]) => key === value)?.[1] || "";
        }
        return String(value);
    }

    /** Short enough for half a day of a week: 8:00, or 8am. */
    formatTime(ms) {
        const date = DateTime.fromMillis(ms);
        return is24HourFormat(localization.timeFormat)
            ? date.toFormat("H:mm")
            : date.toFormat(date.minute ? "h:mma" : "ha").toLowerCase();
    }

    /** "8:00 - 17:00" as the user writes the time, with a day when it does not end on the day it starts. */
    formatTimes(start, stop) {
        const from = DateTime.fromMillis(start);
        const to = DateTime.fromMillis(stop);
        if (this.meta.fields[this.meta.dateStart].type === "date") {
            const last = to.minus({ milliseconds: 1 });
            const days = [from, last].map((date) => date.toLocaleString({ day: "numeric", month: "short" }));
            return from.hasSame(last, "day") ? days[0] : days.join(" - ");
        }
        if (stop - start < 24 * HOUR) {
            return `${this.formatTime(start)} - ${this.formatTime(stop)}`;
        }
        const day = (date) => date.toLocaleString({ day: "numeric", month: "short" });
        return `${day(from)} ${this.formatTime(start)} - ${day(to)} ${this.formatTime(stop)}`;
    }

    // ------------------------------------------------------------------------------------------------ rows

    /** The values a record has for a group: several for a many2many, one false when it has none. */
    groupValues(name, raw) {
        const field = this.meta.fields[name];
        const value = raw[name];
        if (isToMany(field)) {
            return value?.length ? value.map((id) => ({ value: id, label: null })) : [{ value: false }];
        }
        if (field.type === "many2one") {
            return [value ? { value: value[0], label: value[1] } : { value: false }];
        }
        if (field.type === "boolean") {
            return [{ value, label: value ? _t("Yes") : _t("No") }];
        }
        return [{ value: value === undefined ? false : value, label: this.formatValue(name, value) }];
    }

    emptyLabel() {
        return _t("None");
    }

    /** Rows, bars, lines and totals from the records. Runs after a load and after every change on the screen. */
    build() {
        const { fields } = this.meta;
        const root = { children: new Map() };
        const depth = this.groupBy.length;
        const child = (parent, level, value, label, known) => {
            let node = parent.children.get(value);
            if (!node) {
                const name = this.groupBy[level];
                const path = [...(parent.path || []), { name, value }];
                node = {
                    key: JSON.stringify(path.map((step) => step.value)),
                    path,
                    level,
                    known,
                    value,
                    label: label || (value === false ? this.emptyLabel(name) : String(value)),
                    isGroup: level < depth - 1,
                    children: new Map(),
                    records: [],
                };
                parent.children.set(value, node);
            } else if (label && !node.known) {
                node.label = label;
            }
            return node;
        };
        if (!depth) {
            child(root, 0, false, this.meta.string || _t("All"), true);
        }
        for (const row of (depth === 1 && this.server.rows) || []) {
            child(root, 0, row.id, row.name, true);
        }
        const names = this.server.names || {};
        for (const record of this.records.values()) {
            let nodes = [root];
            this.groupBy.forEach((name, level) => {
                nodes = nodes.flatMap((node) =>
                    this.groupValues(name, record.raw).map(({ value, label }) =>
                        child(node, level, value, label || names[name]?.[value])
                    )
                );
            });
            for (const node of depth ? nodes : [root.children.get(false)]) {
                node.records.push(record);
            }
        }
        const order = (name) => {
            const position = new Map((fields[name]?.selection || []).map(([key], index) => [key, index]));
            return (a, b) =>
                Boolean(a.value) - Boolean(b.value) ||
                (position.get(a.value) ?? 0) - (position.get(b.value) ?? 0) ||
                a.label.localeCompare(b.label);
        };
        this.rows = [];
        this.totals = this.columns.map(() => 0);
        let top = 0;
        const visit = (node, visible) => {
            node.top = top;
            if (visible) {
                node.index = this.rows.length;
                this.rows.push(node);
            }
            if (node.isGroup) {
                node.isClosed = this.closed.has(node.key);
                node.height = BAR_HEIGHT + 2;
                top += visible ? node.height : 0;
                node.hours = 0;
                const show = visible && !node.isClosed;
                const children = [...node.children.values()].sort(order(this.groupBy[node.level + 1]));
                for (const under of children) {
                    visit(under, show);
                    node.hours += under.hours;
                }
            } else {
                this.fill(node);
                top += visible ? node.height : 0;
            }
        };
        const nodes = [...root.children.values()];
        const known = nodes.filter((node) => node.known);
        for (const node of [...known, ...nodes.filter((other) => !other.known).sort(order(this.groupBy[0]))]) {
            visit(node, true);
        }
        this.height = top;
        this.links = this.meta.dependsOn ? this.getLinks() : [];
        this.marks = this.getMarks((mark) => mark.row === undefined);
    }

    /** What depends on what, as lines between two bars. A record on several rows gets the line that is shortest. */
    getLinks() {
        const bars = new Map();
        for (const row of this.rows) {
            for (const bar of row.bars || []) {
                const { id } = bar.record;
                bars.set(id, [...(bars.get(id) || []), bar]);
            }
        }
        const links = [];
        for (const [id, own] of bars) {
            const value = own[0].record.raw[this.meta.dependsOn];
            const before = Array.isArray(value) ? (isToMany(this.meta.fields[this.meta.dependsOn]) ? value : [value[0]]) : [];
            for (const other of before) {
                let best = null;
                for (const from of bars.get(other) || []) {
                    for (const to of own) {
                        const distance = Math.abs(to.row.index - from.row.index);
                        best = !best || distance < best.distance ? { from, to, distance } : best;
                    }
                }
                if (best) {
                    const { from, to } = best;
                    links.push({ key: `${other}>${id}`, from, to, isLate: to.record.start < from.record.stop });
                }
            }
        }
        return links;
    }

    /** Marks of the server on the grid; those of one moment are one, as there is no room for two names. */
    getMarks(filter) {
        const { columns } = this;
        const found = new Map();
        for (const mark of (this.server.marks || []).filter(filter)) {
            const { at, name } = mark;
            const isDay = at.length === 10;
            const ms = isDay ? deserializeDate(at).plus({ days: 1 }).toMillis() : this.utc(at);
            if (ms <= columns[0].start || ms > columns.at(-1).stop) {
                continue;
            }
            // The end of a day is the end of its column, not the start of the next one.
            const position = ms === columns.at(-1).stop ? columns.length : toPosition(columns, ms);
            const known = found.get(position);
            found.set(position, {
                key: position,
                position,
                name: known ? `${known.name}, ${name}` : name,
                isDanger: Boolean(known?.isDanger || mark.danger),
                isDone: Boolean(mark.done && (!known || known.isDone)),
            });
        }
        // A name stands before its mark, and has the room there is up to the mark before.
        const marks = [...found.values()].sort((a, b) => a.position - b.position);
        marks.forEach((mark, index) => (mark.room = mark.position - (marks[index - 1]?.position || 0)));
        return marks;
    }

    /** The bars of one row, their lines, its hours and what is known about it. */
    fill(row) {
        const { capacity, capacitySplit } = this.meta;
        const { columns, grid } = this;
        // Hours of a record that is on several rows are divided over them.
        const several = capacitySplit ? this.groupBy.filter((name) => isToMany(this.meta.fields[name])) : [];
        const [first, last] = [columns[0].start, columns[columns.length - 1].stop];
        row.hours = 0;
        row.bars = row.records.map((record) => {
            const [left, right] = getExtent(grid, columns, record.start, record.stop);
            const bar = { key: `${row.key}/${record.id}`, record, row, left, right };
            bar.isCutLeft = record.start < first;
            bar.isCutRight = record.stop > last;
            if (capacity) {
                const times = several.reduce((product, name) => product * (record.raw[name]?.length || 1), 1);
                const amount = (record.raw[capacity] || 0) / times;
                row.hours += share(amount, record.start, record.stop, first, last);
                for (let i = Math.floor(left); i < columns.length && columns[i].start < record.stop; i++) {
                    this.totals[i] += share(amount, record.start, record.stop, columns[i].start, columns[i].stop);
                }
            }
            return bar;
        });
        row.bars.sort((a, b) => a.left - b.left || a.record.start - b.record.start || a.record.id - b.record.id);
        const lanes = Math.max(1, stack(row.bars));
        row.marks = this.getMarks((mark) => mark.row === row.value && mark.row !== undefined);
        row.barTop = ROW_PADDING + (row.marks.length ? MARK_HEIGHT : 0);
        row.height = lanes * BAR_HEIGHT + ROW_PADDING + row.barTop;
        const info = this.server.info[row.value] || {};
        row.capacity = info.capacity;
        row.image = info.image;
        row.note = info.note;
        row.isOver = row.capacity !== undefined && row.hours > row.capacity + 0.01;
        row.unavailable = (info.unavailable || []).map(([start, stop, reason, isLight]) =>
            this.closedPart(this.utc(start), this.utc(stop), reason, isLight)
        );
        row.unavailable = row.unavailable.filter(({ left, right }) => right > left);
    }

    utc(value) {
        const [y, m, d, h, i, s] = value.split(/[- :]/);
        return Date.UTC(y, m - 1, d, h, i, s);
    }

    /** Closed time on the grid. Where bars fill whole (half) days, only a whole one that is closed is drawn as such. */
    closedPart(start, stop, reason, isLight = false) {
        const { columns, grid } = this;
        const from = Math.max(start, columns[0].start);
        const to = Math.min(stop, columns[columns.length - 1].stop);
        if (to <= from) {
            return { left: 0, right: 0 };
        }
        let [left, right] = [from, to].map((ms) => {
            const index = columns.findLastIndex((column) => column.start <= Math.min(ms, columns.at(-1).stop - 1));
            const { start: a, stop: b } = columns[index];
            return index + (ms - a) / (b - a);
        });
        if (grid === "week") {
            [left, right] = [Math.ceil(left * 2 - 0.01) / 2, Math.floor(right * 2 + 0.01) / 2];
        } else if (grid === "month") {
            [left, right] = [Math.ceil(left - 0.01), Math.floor(right + 0.01)];
        } else if (grid === "quarter") {
            const days = (position, round) => {
                const { days } = columns[Math.min(columns.length - 1, Math.floor(position))];
                return Math.floor(position) + round((position % 1) * days) / days;
            };
            [left, right] = [days(left, (day) => Math.ceil(day - 0.05)), days(right, (day) => Math.floor(day + 0.05))];
        }
        return { left, right, reason: reason || false, isLight };
    }

    /** Selects these records and cells, and nothing else. A cell is a day of a row: {row, index}, by its key. */
    select(ids = new Set(), cells = new Map()) {
        if (ids.size || cells.size || this.selection.ids.size || this.selection.cells.size) {
            this.selection = { ids, cells };
            this.bus.trigger("select");
        }
    }

    toggleRow(row) {
        this.select();
        if (!this.closed.delete(row.key)) {
            this.closed.add(row.key);
        }
        this.build();
        this.notify();
    }

    get hasData() {
        return this.rows.length > 0;
    }

    get exportedState() {
        return { scale: this.scale, date: this.isVisited ? this.date : null, range: this.range };
    }
}
