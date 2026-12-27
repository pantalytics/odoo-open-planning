// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { beforeEach } from "@odoo/hoot";
import { hover, pointerDown, pointerUp, queryAllTexts, queryRect } from "@odoo/hoot-dom";
import { animationFrame, mockDate, mockTimeZone } from "@odoo/hoot-mock";
import { defineModels, defineParams, fields, models, mountView, onRpc } from "@web/../tests/web_test_helpers";

export class Worker extends models.Model {
    _name = "worker";
    name = fields.Char();
    _records = [
        { id: 1, name: "Ann" },
        { id: 2, name: "Bob" },
        { id: 3, name: "Cas" },
    ];
}

export class Shift extends models.Model {
    _name = "shift";
    name = fields.Char();
    worker_id = fields.Many2one({ relation: "worker" });
    team_ids = fields.Many2many({ relation: "worker" });
    before_ids = fields.Many2many({ relation: "shift" });
    start = fields.Datetime();
    stop = fields.Datetime();
    hours = fields.Float();
    color = fields.Integer();
    done = fields.Integer();
    is_locked = fields.Boolean();
    repeated = fields.Boolean();
    state = fields.Selection({ selection: [["draft", "Draft"], ["sent", "Sent"]] });
    scope = fields.Selection({ selection: [["this", "Only this"], ["later", "This and later"]] });
    _records = [
        { id: 1, name: "Bar", worker_id: 1, start: "2026-12-21 08:00:00", stop: "2026-12-21 16:00:00", hours: 8, state: "draft", done: 50, color: 3 },
        { id: 2, name: "Door", worker_id: 1, start: "2026-12-23 08:00:00", stop: "2026-12-23 16:00:00", hours: 8, state: "sent" },
        { id: 3, name: "Till", worker_id: 2, start: "2026-12-22 08:00:00", stop: "2026-12-22 16:00:00", hours: 8, state: "sent", team_ids: [1, 2] },
        { id: 4, name: "Open", worker_id: false, start: "2026-12-24 08:00:00", stop: "2026-12-24 16:00:00", hours: 8, state: "draft" },
    ];
    _views = {
        form: `<form><field name="name"/><field name="worker_id"/><field name="start"/><field name="stop"/></form>`,
        "form,cells": `<form><field name="name"/></form>`,
        search: `<search><filter name="by_state" string="By state" context="{'group_by': 'state'}"/><filter name="sent" string="Sent ones" domain="[['state', '=', 'sent']]"/></search>`,
    };

    pan_gantt_write(ids, vals) {
        return this.write(ids, vals);
    }

    pan_gantt_plan(ids, vals) {
        return this.write(ids, vals);
    }
}

// The server's side: the records of the period, all workers as rows, and what is known about Ann.
export const server = {};

export function setupShifts() {
    defineModels([Worker, Shift]);
    defineParams({ lang_parameters: { week_start: 1, time_format: "%H:%M:%S" } });
    beforeEach(serve);
}

function serve() {
    server.loads = [];
    server.extra = { info: { 1: { capacity: 12, unavailable: [["2026-12-25 00:00:00", "2026-12-27 00:00:00", "Holiday"]] } } };
    mockDate("2026-12-22 10:00:00");
    mockTimeZone(0);
    onRpc("pan_gantt_load", function ({ args, kwargs }) {
        const [domain, names, start, stop, groupBy, period] = args;
        server.loads.push([period.first_day, period.last_day, groupBy.join()].join(" "));
        const records = this.env.shift.search_read(
            [...domain, [start, "<", period.stop], [stop, ">", period.start]], names, 0, kwargs.limit || null
        );
        const rows = [{ id: false, name: "Open shifts" }, { id: 1, name: "Ann" }, { id: 2, name: "Bob" }, { id: 3, name: "Cas" }];
        return {
            records,
            count: server.extra.count || records.length,
            rows: groupBy.join() === "worker_id" ? server.extra.rows || rows : null,
            info: groupBy.at(-1) === "worker_id" ? server.extra.info : {},
            marks: server.extra.marks || [],
            names: { team_ids: { 1: "Ann", 2: "Bob", 3: "Cas" } },
        };
    });
}

// The server adds the fields that attributes use; the mock server does not.
const hidden = ["state", "color", "done", "repeated", "scope", "team_ids", "before_ids", "worker_id", "start", "stop"]
    .map((name) => `<field name="${name}" invisible="1"/>`)
    .join("");
export const arch = (attributes = "", inside = `<field name="name"/><field name="hours"/>`) => `
    <pan_gantt date_start="start" date_stop="stop" default_group_by="worker_id" ${attributes.includes("default_scale") ? "" : `default_scale="week"`} label_fields="worker_id,name" show_time="1" ${attributes}>${inside}${hidden}</pan_gantt>`;
export const mount = (attributes, inside, options = {}) =>
    mountView({ type: "pan_gantt", resModel: "shift", arch: arch(attributes, inside), searchViewId: false, ...options });

export const labels = () => queryAllTexts(".o_pan_gantt_name");
export const bar = (id) => `.o_pan_gantt_bar[data-id="${id}"]`;
export const cells = (row) => `.o_pan_gantt_row:eq(${row}) .o_pan_gantt_cells`;
/** Where a column of a row is, for the pointer. */
export const at = (row, column) => {
    const { width, height } = queryRect(cells(row));
    return { relative: true, position: { x: (width * column) / 7, y: height / 2 } };
};
export const drop = (row, column) => pointerUp(cells(row), at(row, column));
export async function dragTo(from, options, toRow, toColumn) {
    await pointerDown(from, options);
    await hover(cells(toRow), at(toRow, toColumn));
    await hover(cells(toRow), at(toRow, toColumn));
    await animationFrame();
}
