// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { describe, expect, test } from "@odoo/hoot";
import { dblclick, hover, pointerDown, pointerUp, queryRect } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { contains, fields, makeServerError, onRpc, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { at, bar, cells, dragTo, drop, mount, server, setupShifts, Shift } from "./pan_gantt_helpers";

setupShifts();
describe.current.tags("desktop");

const LINKS = `depends_on="before_ids" edit_depends="before_ids"`;
const dot = ".o_pan_gantt_dot";
const cross = ".o_pan_gantt_cross";
const stepWrite = (answer = true) =>
    onRpc("shift", "pan_gantt_write", async ({ args, parent }) => {
        expect.step(args.slice(0, 2));
        await parent();
        return answer;
    });

/** From the dot of one bar to another bar. */
async function thread(from, to) {
    await hover(bar(from));
    await animationFrame();
    await pointerDown(dot);
    await hover(cells(3));
    await hover(bar(to));
    await animationFrame();
}

test("drag from the dot of a bar to the one that has to wait", async () => {
    stepWrite();
    await mount(LINKS);
    await thread(1, 3);
    expect(".o_pan_gantt_thread").toHaveCount(1);
    expect(bar(3)).toHaveClass("o_pan_gantt_bar_target");
    await pointerUp(bar(3));
    await animationFrame();
    expect.verifySteps([[[3], { before_ids: [[4, 1]] }]]);
    expect(".o_pan_gantt_link").toHaveCount(1);
    expect(".o_pan_gantt_thread, .o_popover, .modal").toHaveCount(0);
});

test("not to itself, nor to what waits already or cannot change", async () => {
    Shift._records[1].before_ids = [1];
    stepWrite();
    await mount(`${LINKS} readonly="id == 3"`);
    for (const to of [1, 2, 3]) {
        await thread(1, to);
        expect(".o_pan_gantt_bar_target").toHaveCount(0);
        await pointerUp(bar(to));
        await animationFrame();
    }
    expect.verifySteps([]);
});

test("a circle: the words of the model, and the line is not there", async () => {
    expect.errors(1);
    Shift._records[1].before_ids = [1];
    onRpc("shift", "pan_gantt_write", () => {
        throw makeServerError({ type: "ValidationError", message: "You cannot create cyclic dependencies." });
    });
    await mount(LINKS);
    await thread(2, 1);
    await pointerUp(bar(1));
    await animationFrame();
    await animationFrame();
    expect(".modal").toHaveText(/You cannot create cyclic dependencies/);
    expect(".o_pan_gantt_link").toHaveCount(1);
    expect.verifyErrors([/cyclic/]);
});

test("the dot is on the bar where another one follows right away", async () => {
    Object.assign(Shift._records[1], { start: "2026-12-22 08:00:00", stop: "2026-12-22 16:00:00" });
    await mount(LINKS);
    for (const [id, isInside] of [[1, true], [2, false]]) {
        await hover(bar(id));
        await animationFrame();
        expect(queryRect(dot).left < queryRect(bar(id)).right - 1).toBe(isInside);
    }
});

/** Rests the mouse on the upright part of the only line, halfway. */
async function restOnLine(row) {
    const line = queryRect(".o_pan_gantt_link");
    const box = queryRect(cells(row));
    await hover(cells(row), { relative: true, position: { x: line.left + 1 - box.left, y: (line.top + line.bottom) / 2 - box.top } });
    await animationFrame();
}

test("the cross on a line takes the dependency away", async () => {
    // Ann on Monday, then Cas on Thursday: the line goes down over the row of Bob.
    Object.assign(Shift._records[3], { worker_id: 3, before_ids: [1] });
    stepWrite();
    await mount(LINKS);
    expect(cross).toHaveCount(0);
    await restOnLine(2);
    expect(cross).toHaveCount(1);
    await contains(cross).click();
    expect.verifySteps([[[4], { before_ids: [[3, 1]] }]]);
    expect(".o_pan_gantt_link").toHaveCount(0);
    expect(".modal").toHaveCount(0);
});

test("no cross on a line that is not in the field that is written, and no dot without one", async () => {
    Shift._fields.first_ids = fields.Many2many({ relation: "shift" });
    Object.assign(Shift._records[3], { worker_id: 3, before_ids: [1] });
    const extra = `<field name="first_ids" invisible="1"/>`;
    await mount(`depends_on="before_ids" edit_depends="first_ids"`, extra);
    await restOnLine(2);
    expect(cross).toHaveCount(0);
    await hover(bar(1));
    await animationFrame();
    expect(dot).toHaveCount(1);
});

test("a many2one: its one value, and what the screen showed of it", async () => {
    Shift._fields.first_id = fields.Many2one({ relation: "shift" });
    patchWithCleanup(Shift._records[2], { first_id: 2 });
    onRpc("shift", "pan_gantt_write", ({ args }) => expect.step([args[1], args[2].first_id]));
    await mount(`depends_on="first_id" edit_depends="first_id"`, `<field name="first_id" invisible="1"/>`);
    await thread(1, 3);
    await pointerUp(bar(3));
    await animationFrame();
    expect.verifySteps([[{ first_id: 1 }, 2]]);
});

test("after a drag the server may ask one question; a click calls what it said", async () => {
    stepWrite({ message: "1 start too early", method: "move_along", args: [["x"]] });
    onRpc("shift", "move_along", ({ args }) => {
        expect.step(args);
        return [2];
    });
    await mount();
    await dragTo(bar(1), at(1, 0.5), 1, 1.5);
    await drop(1, 1.5);
    await animationFrame();
    expect(".o_notification").toHaveCount(1);
    expect(".o_notification").toHaveText(/1 start too early/);
    const before = server.loads.length;
    await contains(".o_notification_buttons button:contains(Move Along)").click();
    expect.verifySteps([[[1], { start: "2026-12-22 08:00:00", stop: "2026-12-22 16:00:00" }], [[1], ["x"]]]);
    expect(server.loads.length).toBe(before + 1);
    expect(".o_notification").toHaveCount(0);
});

test("a message without a method is shown without a button", async () => {
    stepWrite({ message: "1 starts too early and stays" });
    await mount();
    await dragTo(bar(1), at(1, 0.5), 1, 1.5);
    await drop(1, 1.5);
    await animationFrame();
    expect.verifySteps([[[1], { start: "2026-12-22 08:00:00", stop: "2026-12-22 16:00:00" }]]);
    expect(".o_notification").toHaveText(/1 starts too early and stays/);
    expect(".o_notification_buttons button").toHaveCount(0);
});

test("a double click on the button of the question moves along once", async () => {
    stepWrite({ message: "1 start too early", method: "move_along" });
    onRpc("shift", "move_along", () => {
        expect.step("along");
        return false;
    });
    await mount();
    await dragTo(bar(1), at(1, 0.5), 1, 1.5);
    await drop(1, 1.5);
    await animationFrame();
    await dblclick(".o_notification_buttons button");
    await animationFrame();
    expect.verifySteps([[[1], { start: "2026-12-22 08:00:00", stop: "2026-12-22 16:00:00" }], "along"]);
});

test("a line between two that follow each other in one row comes out under them", async () => {
    Shift._records[1] = { ...Shift._records[1], start: "2026-12-22 08:00:00", stop: "2026-12-22 16:00:00", before_ids: [1] };
    await mount(LINKS);
    expect(queryRect(bar(2)).left - queryRect(bar(1)).right).toBeLessThan(2);
    expect(queryRect(".o_pan_gantt_link").bottom).toBeGreaterThan(queryRect(bar(1)).bottom);
});
