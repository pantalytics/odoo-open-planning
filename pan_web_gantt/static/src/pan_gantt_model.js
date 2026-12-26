// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { browser } from "@web/core/browser/browser";
import { makeContext } from "@web/core/context";
import { Domain } from "@web/core/domain";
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
import { KeepLast, Mutex } from "@web/core/utils/concurrency";
import { Model } from "@web/model/model";
import { getColumns, getExtent, getPeriod, HOUR, share, stack, toPosition } from "./pan_gantt_scales";

const { DateTime } = luxon;

export const BAR_HEIGHT = 26;
export const ROW_PADDING = 5;
export const MARK_HEIGHT = 20;

const isDate = (field) => ["date", "datetime"].includes(field?.type);
const isToMany = (field) => ["many2many", "one2many"].includes(field?.type);

/**
 * @typedef {Object} GanttRecord what the server sent, and its start and stop in milliseconds
 * @typedef {Object} GanttRow a line: a group with rows under it (isGroup), or a row that holds bars
 */
export class PanGanttModel extends Model {
    setup(params) {
        this.meta = { ...params };
        this.keepLast = new KeepLast();
        this.saving = new Mutex();
        this.closed = new Set();
        this.records = new Map();
        this.server = { rows: null, info: {}, count: 0 };
        this.rows = [];
        this.links = [];
        this.marks = [];
        this.totals = [];
        const stored = browser.localStorage.getItem(this.storageKey);
        this.scale = params.state?.scale || (params.scales.includes(stored) ? stored : params.scale);
        this.date = params.state?.date || null;
    }

    get storageKey() {
        return `pan_gantt.scale.${this.meta.resModel}.${this.env.config?.viewId || 0}`;
    }

    /** @param {Object} params what changed: domain, context, groupBy from the search, or scale and date from the view */
    async load(params = {}) {
        for (const key of ["domain", "context", "groupBy"]) {
            if (key in params) {
                this.meta[key] = params[key];
            }
        }
        const { fields, context } = this.meta;
        if (!this.date) {
            const { initial_date } = context || {};
            this.date = initial_date ? deserializeDateTime(initial_date) : DateTime.local();
        }
        const scale = params.scale || this.scale;
        const date = params.date || this.date;
        const asked = (this.meta.groupBy || [])
            .map((name) => name.split(":")[0])
            .filter((name) => fields[name] && !isDate(fields[name]));
        const groupBy = asked.length ? asked : this.meta.defaultGroupBy.filter((name) => fields[name]);
        const period = getPeriod(scale, date, this.meta.weekStart);
        const data = await this.keepLast.add(this.fetch(period, groupBy));
        Object.assign(this, { scale, date, period, groupBy, server: data });
        browser.localStorage.setItem(this.storageKey, scale);
        this.columns = getColumns(scale, period);
        this.records = new Map(data.records.map((raw) => [raw.id, this.makeRecord(raw)]));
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
        return parts.length ? parts.join(" · ") : record.raw.display_name || "";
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

    /** "8:00 - 17:00" as the user writes the time, with a day when it does not end on the day it starts. */
    formatTimes(start, stop) {
        const from = DateTime.fromMillis(start);
        const to = DateTime.fromMillis(stop);
        if (this.meta.fields[this.meta.dateStart].type === "date") {
            const last = to.minus({ milliseconds: 1 });
            const days = [from, last].map((date) => date.toLocaleString({ day: "numeric", month: "short" }));
            return from.hasSame(last, "day") ? days[0] : days.join(" - ");
        }
        // Short enough for half a day of a week: 8:00 - 17:00, or 8am - 5pm.
        const time = is24HourFormat(localization.timeFormat)
            ? (date) => date.toFormat("H:mm")
            : (date) => date.toFormat(date.minute ? "h:mma" : "ha").toLowerCase();
        if (stop - start < 24 * HOUR) {
            return `${time(from)} - ${time(to)}`;
        }
        const day = (date) => date.toLocaleString({ day: "numeric", month: "short" });
        return `${day(from)} ${time(from)} - ${day(to)} ${time(to)}`;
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
        return [...found.values()];
    }

    /** The bars of one row, their lines, its hours and what is known about it. */
    fill(row) {
        const { capacity, capacitySplit } = this.meta;
        const { columns, scale } = this;
        // Hours of a record that is on several rows are divided over them.
        const several = capacitySplit ? this.groupBy.filter((name) => isToMany(this.meta.fields[name])) : [];
        const [first, last] = [columns[0].start, columns[columns.length - 1].stop];
        row.hours = 0;
        row.bars = row.records.map((record) => {
            const [left, right] = getExtent(scale, columns, record.start, record.stop);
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
        const { columns, scale } = this;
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
        if (scale === "week") {
            [left, right] = [Math.ceil(left * 2 - 0.01) / 2, Math.floor(right * 2 + 0.01) / 2];
        } else if (scale === "month") {
            [left, right] = [Math.ceil(left - 0.01), Math.floor(right + 0.01)];
        }
        return { left, right, reason: reason || false, isLight };
    }

    toggleRow(row) {
        if (!this.closed.delete(row.key)) {
            this.closed.add(row.key);
        }
        this.build();
        this.notify();
    }

    // --------------------------------------------------------------------------------------------- changes

    /** The values a row stands for. A many2many group is not one of them: a drag would drop the other values. */
    rowValues(row) {
        const values = {};
        for (const { name, value } of row.path) {
            const field = this.meta.fields[name];
            if (field && !isToMany(field)) {
                values[name] = value;
            }
        }
        return values;
    }

    /** The one value of a many2many a row stands for, for the fields of which a drag swaps that one: {name: id}. */
    swapValues(row) {
        const { swap } = this.meta;
        return Object.fromEntries(row.path.filter(({ name }) => swap.includes(name)).map(({ name, value }) => [name, value]));
    }

    /** What to write for a record that goes to another time or row; empty when nothing changes. */
    changes(record, { start, stop, from, to }) {
        const { dateStart, dateStop, fields } = this.meta;
        const values = {};
        if (start !== record.start) {
            values[dateStart] = this.fromMillis(dateStart, start);
        }
        if (stop !== record.stop && !fields[dateStop].readonly) {
            values[dateStop] = this.fromMillis(dateStop, stop);
        }
        if (from && to && from !== to) {
            const old = this.rowValues(from);
            for (const [name, value] of Object.entries(this.rowValues(to))) {
                if (old[name] !== value && !fields[name].readonly) {
                    values[name] = value;
                }
            }
            const swapped = this.swapValues(from);
            for (const [name, value] of Object.entries(this.swapValues(to))) {
                if (swapped[name] !== value && !fields[name].readonly) {
                    values[name] = [...(swapped[name] ? [[3, swapped[name]]] : []), ...(value ? [[4, value]] : [])];
                }
            }
        }
        return values;
    }

    /** The ids of a many2many after the commands of changes(). */
    swappedIds(record, name, commands) {
        const ids = new Set(record.raw[name]);
        for (const [command, id] of commands) {
            command === 3 ? ids.delete(id) : ids.add(id);
        }
        return [...ids];
    }

    /** Whether a drop on this row would write anything the row stands for. */
    canDropOn(from, to) {
        if (from.key === to.key) {
            return true;
        }
        if (this.meta.fixedRows) {
            return false;
        }
        const old = { ...this.rowValues(from), ...this.swapValues(from) };
        const changed = Object.entries({ ...this.rowValues(to), ...this.swapValues(to) }).filter(([name, value]) => old[name] !== value);
        return changed.length > 0 && changed.every(([name]) => !this.meta.fields[name].readonly);
    }

    /** Shows a change that is not saved yet. */
    preview(record, values) {
        const { dateStart, dateStop, fields } = this.meta;
        const shown = { ...values };
        if (dateStart in values && fields[dateStop].readonly) {
            const moved = this.toMillis(dateStart, values[dateStart]) - record.start;
            shown[dateStop] = this.fromMillis(dateStop, record.stop + moved);
        }
        for (const [name, value] of Object.entries(values)) {
            if (fields[name].type === "many2one" && value) {
                const step = this.rows.find((other) => other.path.some((s) => s.name === name && s.value === value));
                shown[name] = [value, step?.label || ""];
            } else if (isToMany(fields[name])) {
                shown[name] = this.swappedIds(record, name, value);
            }
        }
        this.records.set(record.id, this.makeRecord({ ...record.raw, ...shown }));
        this.build();
        this.notify();
    }

    /** What the screen showed of a record, for the server to see whether somebody changed it meanwhile. */
    seen(record) {
        const { dateStart, dateStop, fields, label, swap } = this.meta;
        const shown = label.filter((name) => fields[name].type === "many2one");
        const names = [dateStart, dateStop, ...this.groupBy, ...shown];
        const value = (name) => (fields[name].type === "many2one" ? record.raw[name] && record.raw[name][0] : record.raw[name]);
        return Object.fromEntries(
            names
                .filter((name) => !isToMany(fields[name]) || swap.includes(name))
                .map((name) => [name, value(name)])
        );
    }

    /**
     * Shows the change at once, saves it, and reads again what the server made of it. When somebody changed the record
     * since it was read the server refuses, and the screen is read again.
     */
    async save(record, values, extra = {}) {
        const { resModel, context } = this.meta;
        this.preview(record, values);
        try {
            await this.saving.exec(() =>
                this.orm.call(
                    resModel,
                    "pan_gantt_write",
                    [[record.id], { ...values, ...extra }, this.seen(record)],
                    { context }
                )
            );
        } catch (error) {
            // Without a connection there is nothing to read again either.
            this.putBack(record);
            this.load().catch(() => {});
            throw error;
        }
        await this.load();
    }

    /** Shows a record as it was before a change that is not saved. */
    putBack(record) {
        if (this.records.has(record.id)) {
            this.records.set(record.id, record);
            this.build();
            this.notify();
        }
    }

    async copy(record, values) {
        const { resModel, context, swap } = this.meta;
        for (const name of swap.filter((other) => other in values)) {
            values[name] = [[6, 0, this.swappedIds(record, name, values[name])]];
        }
        try {
            await this.saving.exec(() => this.orm.call(resModel, "copy", [[record.id], values], { context }));
        } finally {
            await this.load();
        }
    }

    /** The records somebody can choose for an empty spot of a row: in the search, without a time, and of that row. */
    planDomain(row) {
        const { dateStart, dateStop, domain, plan } = this.meta;
        const ofRow = [
            ...Object.entries(this.rowValues(row)).map(([name, value]) => [name, "=", value]),
            // Nobody has it yet, or who the row is of.
            ...Object.entries(this.swapValues(row)).map(([name, value]) => (value ? [name, "in", [value, false]] : [name, "=", false])),
        ];
        const withoutTime = ["|", [dateStart, "=", false], [dateStop, "=", false]];
        return Domain.and([domain || [], new Domain(plan), withoutTime, ofRow]).toList(user.evalContext);
    }

    /** Gives a record without a time this one, and the row. */
    async plan(id, row, start, stop) {
        const { dateStart, dateStop, resModel, context } = this.meta;
        const values = {
            [dateStart]: this.fromMillis(dateStart, start),
            [dateStop]: this.fromMillis(dateStop, stop),
        };
        for (const [name, value] of Object.entries(this.swapValues(row))) {
            if (value) {
                values[name] = [[4, value]];
            }
        }
        try {
            await this.saving.exec(() =>
                this.orm.call(resModel, "pan_gantt_plan", [[id], values, dateStart, dateStop], {
                    context: { ...context, pan_gantt_scale: this.scale },
                })
            );
        } finally {
            await this.load();
        }
    }

    async remove(record, extra = {}) {
        const { resModel, context } = this.meta;
        try {
            await this.saving.exec(() =>
                this.orm.unlink(resModel, [record.id], { context: { ...context, ...extra } })
            );
        } finally {
            await this.load();
        }
    }

    /** The defaults for a new record in a row, with a time when there is one. */
    newContext(row, start, stop) {
        const { dateStart, dateStop, context } = this.meta;
        const defaults = { pan_gantt_scale: this.scale };
        for (const [name, value] of Object.entries(row ? this.rowValues(row) : {})) {
            defaults[`default_${name}`] = value;
        }
        for (const [name, value] of Object.entries(row ? this.swapValues(row) : {})) {
            defaults[`default_${name}`] = value ? [[4, value]] : [];
        }
        if (start !== undefined) {
            defaults[`default_${dateStart}`] = this.fromMillis(dateStart, start);
            defaults[`default_${dateStop}`] = this.fromMillis(dateStop, stop);
        }
        return makeContext([context, defaults]);
    }

    /** From this day to that one, at the hours a day starts and stops in this view. */
    wholeDays(first, last) {
        const at = (ms, hours) =>
            DateTime.fromMillis(ms).startOf("day").set({ hour: Math.floor(hours), minute: Math.round((hours % 1) * 60) });
        const { dayStart, dayStop } = this.meta;
        const stop = at(last, dayStop);
        return [at(first, dayStart).toMillis(), (dayStop <= dayStart ? stop.plus({ days: 1 }) : stop).toMillis()];
    }

    get hasData() {
        return this.rows.length > 0;
    }

    get exportedState() {
        return { scale: this.scale, date: this.date };
    }

    /** What a button in the header gets to know about the screen, as context. */
    get buttonContext() {
        const { start, stop } = this.period;
        return {
            ...this.meta.context,
            pan_gantt_scale: this.scale,
            pan_gantt_start: serializeDateTime(start),
            pan_gantt_stop: serializeDateTime(stop),
            pan_gantt_first_day: serializeDate(start),
            pan_gantt_last_day: serializeDate(stop.minus({ days: 1 })),
            pan_gantt_domain: this.meta.domain,
        };
    }
}
