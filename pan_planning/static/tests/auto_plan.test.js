// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { expect, test } from "@odoo/hoot";
import { click } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { getService, mockService, mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";
import { MainComponentsContainer } from "@web/core/main_components_container";
import "@pan_planning/auto_plan";
import { registry } from "@web/core/registry";

const show = { type: "ir.actions.act_window", res_model: "pan.planning.shift", views: [[false, "list"]] };
const undo = [{ id: 7, seen: "2030-01-02T09:00:00", made: false, single: false }];

async function run(params) {
    await mountWithCleanup(MainComponentsContainer);
    mockService("action", {
        doAction(action) {
            expect.step(action.res_model || action);
        },
    });
    const showAutoPlan = registry.category("actions").get("pan_planning.auto_plan");
    const env = { services: { action: getService("action"), notification: getService("notification"), orm: getService("orm") } };
    const next = showAutoPlan(env, { params });
    await animationFrame();
    return next;
}

test("the shifts of Auto Plan can be looked at", async () => {
    await run({ message: "2 shifts planned.", type: "success", show, undo });
    expect(".o_notification_content").toHaveText("2 shifts planned.");
    await click(".o_notification_buttons button:contains(View)");
    await animationFrame();
    expect.verifySteps(["pan.planning.shift"]);
    expect(".o_notification").toHaveCount(0);
});

test("Undo tells the server what was seen, once, and reads the screen again", async () => {
    onRpc("pan.planning.shift", "action_undo_auto_plan", ({ args }) => {
        expect.step(args);
        return { message: "2 shifts undone.", type: "success" };
    });
    await run({ message: "2 shifts planned.", type: "success", show, undo });
    const button = document.querySelector(".o_notification_buttons button:last-child");
    button.click();
    button.click();
    await animationFrame();
    await animationFrame();
    expect.verifySteps([[undo], "soft_reload"]);
    expect(".o_notification_content").toHaveText("2 shifts undone.");
});

test("nothing planned: nothing to undo, and the list is read again", async () => {
    const next = { type: "ir.actions.act_window_close" };
    expect(await run({ message: "Nothing planned.", type: "warning", next })).toBe(next);
    expect(".o_notification_buttons button").toHaveCount(0);
});
