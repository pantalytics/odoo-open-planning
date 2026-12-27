// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { expect, test } from "@odoo/hoot";
import { click } from "@odoo/hoot-dom";
import { advanceTime, animationFrame, Deferred } from "@odoo/hoot-mock";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { defineModels, fields, getService, makeServerError, models, mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";
import { WebClient } from "@web/webclient/webclient";
import "@pan_planning/shift_done";

class Schedule extends models.Model {
    _name = "pan.planning.schedule";
    times = fields.Char();
    _records = [
        { id: 2, times: "Monday" },
        { id: 4, times: "Tuesday" },
        { id: 6, times: "Wednesday" },
    ];
    _views = {
        kanban: `<kanban><templates><t t-name="card">
            <field name="times"/><button name="action_take" type="object" string="Take"/>
        </t></templates></kanban>`,
    };
}

defineMailModels();
defineModels([Schedule]);

test("a second tap does not take the shift that slides under the finger", async () => {
    onRpc("pan.planning.schedule", "action_take", function ({ args }) {
        const [id] = args[0];
        const { times } = this.env["pan.planning.schedule"].browse(id)[0];
        expect.step(times);
        this.env["pan.planning.schedule"].unlink([id]);
        return {
            type: "ir.actions.client",
            tag: "pan_planning.shift_done",
            params: { title: "This shift is yours now.", message: times },
        };
    });
    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        type: "ir.actions.act_window",
        res_model: "pan.planning.schedule",
        views: [[false, "kanban"]],
    });
    const first = ".o_kanban_record:not(.o_kanban_ghost):first button[name=action_take]";
    await click(first);
    await animationFrame();
    await animationFrame();
    expect.verifySteps(["Monday"]);
    expect(".o_notification_content").toHaveText("This shift is yours now. Monday");
    expect(".o_kanban_record:not(.o_kanban_ghost)").toHaveCount(2);
    expect(first).toHaveStyle({ "pointer-events": "none" });
    // What the browser finds under the finger, 0.9 s later.
    await advanceTime(900);
    const { x, y, width, height } = document.querySelector("button[name=action_take]").getBoundingClientRect();
    expect(document.elementFromPoint(x + width / 2, y + height / 2)?.closest("button, .o_kanban_record") || null).toBe(null);
    await advanceTime(700);
    expect(first).not.toHaveStyle({ "pointer-events": "none" });
    await click(first);
    await animationFrame();
    expect.verifySteps(["Tuesday"]);
    await advanceTime(1600);
});

test("from the tap on, a second one does not open the card behind the button", async () => {
    expect.errors(1);
    const answer = new Deferred();
    onRpc("pan.planning.schedule", "action_take", () => answer);
    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        type: "ir.actions.act_window",
        res_model: "pan.planning.schedule",
        views: [[false, "kanban"]],
    });
    const record = ".o_kanban_record:not(.o_kanban_ghost):first";
    await click(`${record} button[name=action_take]`);
    await animationFrame();
    expect(record).toHaveStyle({ "pointer-events": "none" });
    // However long the server needs.
    await advanceTime(5000);
    expect(record).toHaveStyle({ "pointer-events": "none" });
    answer.reject(makeServerError({ message: "You are off then." }));
    await animationFrame();
    await advanceTime(10);
    expect(record).not.toHaveStyle({ "pointer-events": "none" });
    expect.verifyErrors(["You are off then."]);
});
