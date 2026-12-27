// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { expect, test } from "@odoo/hoot";
import { hover, keyDown, keyUp, pointerDown } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { Shift, at, cells, drop, mount, setupShifts } from "@pan_web_gantt/../tests/pan_gantt_helpers";
import { contains, fields, onRpc } from "@web/../tests/web_test_helpers";

defineMailModels();
setupShifts();

test.tags("desktop");
test("days chosen in several rows go to the server at once, without asking for a time", async () => {
    onRpc("shift", "action_fill_rows", ({ args }) => {
        expect.step(args);
        return [];
    });
    await mount(`js_class="pan_planning_shift_gantt" multi_create_view="cells"`);
    await keyDown("Control");
    await pointerDown(cells(2), at(2, 0.5));
    await hover(cells(3), at(3, 1.5));
    await hover(cells(3), at(3, 1.5));
    await animationFrame();
    await drop(3, 1.5);
    await keyUp("Control");
    await animationFrame();
    await contains(".o_pan_gantt_add").click();
    expect(".o_multi_create_popover .o_time_picker_input").toHaveCount(0);
    await contains(".o_multi_create_popover .o_field_widget[name=name] input").edit("Fair");
    await contains(".o_multi_create_popover .btn-primary").click();
    await animationFrame();
    const days = ["2026-12-21", "2026-12-22"];
    expect.verifySteps([[{ name: "Fair" }, [[{ worker_id: 2 }, days], [{ worker_id: 3 }, days]]]]);
});

test.tags("desktop");
test("the form knows the order of the row, asks for its line, and forgets that for the next one", async () => {
    Shift._fields.worker_id = fields.Many2one({ relation: "worker", readonly: true });
    Shift._views["form,cells"] = `<form><field name="name" required="context.get('default_worker_id')"/><field name="worker_id" invisible="1"/></form>`;
    onRpc("shift", "action_fill_rows", ({ args }) => {
        expect.step(args[0].name);
        return [];
    });
    await mount(`js_class="pan_planning_shift_gantt" multi_create_view="cells"`);
    const choose = async (from, to) => {
        await keyDown("Control");
        await pointerDown(cells(from), at(from, 0.5));
        await hover(cells(to), at(to, 1.5));
        await hover(cells(to), at(to, 1.5));
        await animationFrame();
        await drop(to, 1.5);
        await keyUp("Control");
        await animationFrame();
        await contains(".o_pan_gantt_add").click();
    };
    const name = ".o_multi_create_popover .o_field_widget[name=name]";
    await choose(2, 2);
    expect(name).toHaveClass("o_required_modifier");
    await contains(`${name} input`).edit("Line of Bob");
    await contains(".o_multi_create_popover .btn-primary").click();
    await animationFrame();
    await choose(3, 3);
    expect(name).toHaveClass("o_required_modifier");
    expect(`${name} input`).toHaveValue("");
    await contains(".o_multi_create_popover .btn-primary").click();
    expect.verifySteps(["Line of Bob"]);
    await contains(".o_pan_gantt").click();
    await choose(2, 3);
    expect(name).not.toHaveClass("o_required_modifier");
});
