// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { beforeEach, expect, test } from "@odoo/hoot";
import { mockDate, mockTimeZone } from "@odoo/hoot-mock";
import { defineProjectModels, ProjectTask } from "@project/../tests/project_models";
import { fields, mountView, onRpc } from "@web/../tests/web_test_helpers";
import { moveEventToDate } from "@web/../tests/views/calendar/calendar_test_helpers";

defineProjectModels();

const arch = `
    <calendar date_start="date_deadline" mode="month" js_class="project_task_calendar" hide_time="true">
        <field name="pan_has_orders" invisible="1"/>
        <field name="pan_planned_start"/>
    </calendar>`;

beforeEach(() => {
    mockDate("2030-01-09 10:00:00");
    mockTimeZone(0);
    ProjectTask._fields.pan_planned_start = fields.Datetime();
    ProjectTask._fields.pan_has_orders = fields.Boolean();
    ProjectTask._records = [
        { id: 1, name: "Planned", pan_planned_start: "2030-01-08 08:00:00", date_deadline: "2030-01-10 16:00:00", state: "01_in_progress" },
        { id: 2, name: "Only a deadline", date_deadline: "2030-01-16 16:00:00", state: "01_in_progress" },
        { id: 3, name: "Long", pan_planned_start: "2029-11-01 08:00:00", date_deadline: "2030-03-10 16:00:00", state: "01_in_progress" },
    ];
    onRpc("has_access", () => true);
    onRpc("get_unusual_days", () => ({}));
    onRpc("project.task", "write", ({ args }) => {
        expect.step(args);
    });
});

test.tags("desktop");
test("a planned task lasts from its start to its deadline, and moving it moves both", async () => {
    await mountView({ type: "calendar", resModel: "project.task", arch });
    // It began before what the month shows and ends after it.
    expect(`.fc-event[data-event-id="3"]`).toHaveCount(5);
    // Held in its middle, on the 9th.
    await moveEventToDate(1, "2030-01-10");
    expect.verifySteps([[[1], { pan_planned_start: "2030-01-09 08:00:00", date_deadline: "2030-01-11 16:00:00" }]]);
    await moveEventToDate(2, "2030-01-17");
    expect.verifySteps([[[2], { date_deadline: "2030-01-17 16:00:00" }]]);
});
