// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { beforeEach, expect, test } from "@odoo/hoot";
import { animationFrame, disableAnimations, mockDate, mockTimeZone } from "@odoo/hoot-mock";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { contains, defineModels, fields, models, mountView, onRpc, preloadBundle } from "@web/../tests/web_test_helpers";

class Template extends models.Model {
    _name = "pan.planning.template";
    name = fields.Char();
    _records = [
        { id: 1, name: "07:00 - 12:00" },
        { id: 2, name: "22:00 - 06:30" },
    ];
}

class Shift extends models.Model {
    _name = "pan.planning.shift";
    start = fields.Datetime();
    stop = fields.Datetime();
    template_id = fields.Many2one({ relation: "pan.planning.template" });
    _views = {
        "form,days": `<form><field name="template_id" widget="selection_badge"/></form>`,
    };
}

defineMailModels();
defineModels([Shift, Template]);

const arch = `
    <calendar date_start="start" date_stop="stop" mode="month"
        js_class="pan_planning_shift_calendar" multi_create_view="days"/>`;

preloadBundle("web.fullcalendar_lib");

beforeEach(() => {
    disableAnimations();
    mockDate("2030-01-09 10:00:00");
    mockTimeZone(1);
    onRpc("has_access", () => true);
});

test.tags("desktop");
test("a template fills the days that were chosen, without asking for a time", async () => {
    onRpc("pan.planning.shift", "action_create_days", ({ args }) => {
        expect.step(args);
        return [];
    });
    await mountView({ type: "calendar", resModel: "pan.planning.shift", arch });
    const { drop, moveTo } = await contains(`.fc-day[data-date="2030-01-08"]`).drag();
    await moveTo(`.fc-day[data-date="2030-01-10"]`);
    await animationFrame();
    await drop();
    await animationFrame();
    await contains(".o_multi_selection_buttons .btn:contains(Add)").click();
    expect(".o_multi_create_popover .o_time_picker_input").toHaveCount(0);
    await contains(".o_multi_create_popover .o_selection_badge:contains(22:00)").click();
    await contains(".o_multi_create_popover .popover-footer .btn-primary").click();
    expect.verifySteps([[{ template_id: 2 }, ["2030-01-08", "2030-01-09", "2030-01-10"]]]);
});
