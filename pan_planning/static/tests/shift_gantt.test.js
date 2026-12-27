// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { expect, test } from "@odoo/hoot";
import { hover, keyDown, keyUp, pointerDown } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { at, cells, drop, mount, setupShifts } from "@pan_web_gantt/../tests/pan_gantt_helpers";
import { contains, onRpc } from "@web/../tests/web_test_helpers";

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
