// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { makeContext } from "@web/core/context";
import { Domain } from "@web/core/domain";
import { serializeDate, serializeDateTime } from "@web/core/l10n/dates";
import { user } from "@web/core/user";
import { isToMany, PanGanttData } from "./pan_gantt_data";
import { countDays, HOUR, shift } from "./pan_gantt_scales";

const { DateTime } = luxon;

/** What the hands change, and how it is saved. */
export class PanGanttModel extends PanGanttData {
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

    /** How far a drop moves a record as a whole, by the clock on the wall; null when it makes it longer or shorter. */
    stepOf(record, { start, stop }) {
        const day = (ms) => DateTime.fromMillis(ms).startOf("day");
        const step = this.grid === "day" ? { ms: start - record.start } : { days: countDays(day(record.start), day(start)) };
        const moved = this.moved(record, step);
        return moved.start === start && moved.stop === stop ? step : null;
    }

    moved(record, step) {
        return { start: shift(record.start, step), stop: shift(record.stop, step) };
    }

    /** Shows a change that is not saved yet. */
    preview(record, values) {
        this.show(record, values);
        this.build();
        this.notify();
    }

    show(record, values) {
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
    }

    /** What the screen showed of a record, for the server to see whether somebody changed it meanwhile. */
    seen(record, changed = []) {
        const { dateStart, dateStop, editDepends, fields, label, swap } = this.meta;
        const shown = label.filter((name) => fields[name].type === "many2one");
        const names = [dateStart, dateStop, ...this.groupBy, ...shown];
        if (changed.includes(editDepends) && !isToMany(fields[editDepends])) {
            names.push(editDepends);
        }
        const value = (name) => (fields[name].type === "many2one" ? record.raw[name] && record.raw[name][0] : record.raw[name]);
        return Object.fromEntries(
            names
                .filter((name) => !isToMany(fields[name]) || swap.includes(name))
                .map((name) => [name, value(name)])
        );
    }

    /**
     * Shows the change at once, saves it, and reads again what the server made of it. When somebody changed the record
     * since it was read the server refuses, and the screen is read again. Returns what pan_gantt_write does.
     */
    async save(record, values, extra = {}) {
        const { resModel, context } = this.meta;
        const seen = this.seen(record, Object.keys(values));
        this.preview(record, values);
        let result;
        try {
            result = await this.saving.exec(() =>
                this.orm.call(
                    resModel,
                    "pan_gantt_write",
                    [[record.id], { ...values, ...extra }, seen],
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
        return result;
    }

    /** The same for several records, all of them or none. They stay selected, to move them again. */
    async saveAll(changes) {
        const { resModel, context } = this.meta;
        const ids = changes.map(({ record }) => record.id);
        const args = changes.map(({ record, values, extra }) => [
            record.id,
            { ...values, ...extra },
            this.seen(record, Object.keys(values)),
        ]);
        changes.forEach(({ record, values }) => this.show(record, values));
        this.build();
        this.notify();
        const reload = async () => {
            await this.load();
            this.select(new Set(ids.filter((id) => this.records.has(id))));
        };
        let result;
        try {
            result = await this.saving.exec(() => this.orm.call(resModel, "pan_gantt_write_many", [args], { context }));
        } catch (error) {
            changes.forEach(({ record }) => this.putBack(record));
            reload().catch(() => {});
            throw error;
        }
        await reload();
        return result;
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

    // --------------------------------------------------------------------------------------------- selection

    canRemove(record) {
        return this.meta.canDelete && this.canMove(record);
    }

    /** Whether cells can be selected, to make a record in each: a column has to be a day. */
    get canSelectCells() {
        const { canCreate, multiCreateView } = this.meta;
        return Boolean(multiCreateView && canCreate && ["week", "month"].includes(this.grid));
    }

    /** Selecting is there when something can be done with it. */
    get canSelect() {
        const { buttons, canDelete } = this.meta;
        return canDelete || this.canSelectCells || buttons.some(({ ofSelection }) => ofSelection);
    }

    get selectedRecords() {
        return [...this.selection.ids].map((id) => this.records.get(id)).filter(Boolean);
    }

    toggleRecord({ id }) {
        const ids = new Set(this.selection.ids);
        ids.delete(id) || ids.add(id);
        this.select(ids, this.selection.cells);
    }

    toggleCell(row, index) {
        if (!this.canSelectCells || row.isGroup) {
            return;
        }
        const cells = new Map(this.selection.cells);
        const key = `${row.key}|${index}`;
        cells.delete(key) || cells.set(key, { row, index });
        this.select(this.selection.ids, cells);
    }

    /** Adds what is between two rows and two positions: the bars, and the cells of days. */
    selectArea(rows, [left, right]) {
        const ids = new Set(this.selection.ids);
        const cells = new Map(this.selection.cells);
        const [first, last] = rows.map(({ index }) => index).sort((a, b) => a - b);
        if (this.canSelectCells) {
            [left, right] = [Math.floor(left), Math.min(this.columns.length, Math.ceil(right))];
        }
        for (const row of this.rows.slice(first, last + 1).filter(({ isGroup }) => !isGroup)) {
            for (const bar of row.bars) {
                if (bar.left < right && bar.right > left) {
                    ids.add(bar.record.id);
                }
            }
            for (let index = left; this.canSelectCells && index < right; index++) {
                cells.set(`${row.key}|${index}`, { row, index });
            }
        }
        this.select(ids, cells);
    }

    /** One new record in every selected cell, with the values of one form. All of them or none. */
    async createSelected({ record, timeRange }) {
        const { dateStart, dateStop, fields, resModel } = this.meta;
        const cells = [...this.selection.cells.values()];
        const values = await record.getChanges();
        const time = ({ hour, minute }) => ({ hour, minute });
        const records = cells.map(({ row, index }) => {
            const { date, start: day } = this.columns[index];
            let [start, stop] = this.wholeDays(day, day);
            if (timeRange) {
                const [from, to] = [date.set(time(timeRange.start)), date.set(time(timeRange.end))];
                [start, stop] = [from, to > from ? to : to.plus({ days: 1 })].map((at) => at.toMillis());
            }
            const ofRow = Object.entries(this.rowValues(row)).filter(([name]) => !fields[name].readonly);
            const ofSwap = Object.entries(this.swapValues(row)).map(([name, value]) => [name, value ? [[4, value]] : []]);
            return {
                ...values,
                ...Object.fromEntries([...ofRow, ...ofSwap]),
                [dateStart]: this.fromMillis(dateStart, start),
                [dateStop]: this.fromMillis(dateStop, stop),
            };
        });
        try {
            await this.saving.exec(() => this.orm.create(resModel, records, { context: this.newContext() }));
        } finally {
            await this.load();
        }
    }

    // ------------------------------------------------------------------------------------ what depends on what

    /** The ids a record waits for, in the field a line is written to. */
    waitsFor(record) {
        const { editDepends, fields } = this.meta;
        const value = record.raw[editDepends];
        return isToMany(fields[editDepends]) ? value || [] : value ? [value[0]] : [];
    }

    /** Whether the second record can be made to wait for the first. A circle is for the model to refuse. */
    canLink(first, second) {
        return first.id !== second.id && this.canMove(second) && !this.waitsFor(second).includes(first.id);
    }

    /** A line can come from more than the field that is written, as when depends_on is worked out. */
    canUnlink({ from, to }) {
        return this.canMove(to.record) && this.waitsFor(to.record).includes(from.record.id);
    }

    link(first, second, on) {
        const { editDepends, fields } = this.meta;
        const value = isToMany(fields[editDepends]) ? [[on ? 4 : 3, first.id]] : on && first.id;
        return this.save(second, { [editDepends]: value });
    }

    // ----------------------------------------------------------------------------------------------- split

    /** Whether a record can be cut in two; the second part is a new record. */
    canSplit(record) {
        const { canCreate, split } = this.meta;
        return Boolean(split && canCreate && this.canResize(record) && this.cutAt(record, record.start, false) !== null);
    }

    /**
     * The moment nearest to this one where a record can be cut: a change of day, or a quarter of an hour. A record of
     * days is only cut between two days. Null when there is no such moment in it.
     */
    cutAt({ start, stop }, ms, byDay) {
        const { dateStart, dateStop, fields } = this.meta;
        const isInside = (at) => at > start && at < stop;
        const nearest = (moments) =>
            moments.filter(isInside).reduce((best, at) => (best === null || Math.abs(at - ms) < Math.abs(best - ms) ? at : best), null);
        if (byDay || [dateStart, dateStop].some((name) => fields[name].type === "date")) {
            const first = DateTime.fromMillis(start).startOf("day").plus({ days: 1 });
            const last = DateTime.fromMillis(stop - 1).startOf("day");
            const day = DateTime.fromMillis(Math.max(start, Math.min(stop, ms))).startOf("day");
            return nearest([first, day, day.plus({ days: 1 }), last].map((date) => date.toMillis()));
        }
        const quarter = HOUR / 4;
        const at = Math.round(ms / quarter) * quarter;
        const [first, last] = [Math.floor(start / quarter + 1) * quarter, Math.ceil(stop / quarter - 1) * quarter];
        return nearest([Math.max(first, Math.min(last, at))]);
    }

    /** Cuts a record in two: the first part keeps the record, the second is a copy. */
    async split(record, at) {
        const { dateStart, dateStop, resModel, context } = this.meta;
        const first = { [dateStop]: this.fromMillis(dateStop, at) };
        const second = { [dateStart]: this.fromMillis(dateStart, at) };
        try {
            await this.saving.exec(() =>
                this.orm.call(resModel, "pan_gantt_split", [[record.id], first, second, this.seen(record)], { context })
            );
        } finally {
            await this.load();
        }
    }

    // ---------------------------------------------------------------------------------- what has no time yet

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

    /** Calls the method the server offered after a change, and shows what it says it changed. */
    async follow({ method, args = [], ids }) {
        const { resModel, context } = this.meta;
        let changed;
        try {
            changed = await this.saving.exec(() => this.orm.call(resModel, method, [ids, ...args], { context }));
        } finally {
            await this.load({ highlight: Array.isArray(changed) ? changed : [] });
        }
    }

    /** Gives a record without a time this one, and the row. Returns what pan_gantt_plan does. */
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
            return await this.saving.exec(() =>
                this.orm.call(resModel, "pan_gantt_plan", [[id], values, dateStart, dateStop], {
                    context: { ...context, pan_gantt_scale: this.grid },
                })
            );
        } finally {
            await this.load();
        }
    }

    async remove(ids, extra = {}) {
        const { resModel, context } = this.meta;
        try {
            await this.saving.exec(() =>
                this.orm.unlink(resModel, ids, { context: { ...context, ...extra } })
            );
        } finally {
            await this.load();
        }
    }

    /** The defaults for a new record in a row, with a time when there is one. */
    newContext(row, start, stop) {
        const { dateStart, dateStop, context } = this.meta;
        const defaults = { pan_gantt_scale: this.grid };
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
