// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { describe, expect, test } from "@odoo/hoot";
import { hover, keyDown, keyUp, pointerDown, press, queryAll, queryFirst, queryRect } from "@odoo/hoot-dom";
import { advanceTime, animationFrame } from "@odoo/hoot-mock";
import { contains, makeServerError, mockService, onRpc } from "@web/../tests/web_test_helpers";
import { at, bar, cells, dragTo, drop, mount, server, setupShifts } from "./pan_gantt_helpers";

setupShifts();
describe.current.tags("desktop");

const box = ".o_pan_gantt_selection";
const NEW = `multi_create_view="cells" day_start="8" day_stop="16.5"`;
const selected = () => queryAll(".o_pan_gantt_bar_selected").map((el) => Number(el.dataset.id));

async function dragOver([fromRow, fromColumn], [toRow, toColumn], key = "Control") {
    await keyDown(key);
    await pointerDown(cells(fromRow), at(fromRow, fromColumn));
    await hover(cells(toRow), at(toRow, toColumn));
    await hover(cells(toRow), at(toRow, toColumn));
    await animationFrame();
    await drop(toRow, toColumn);
    await keyUp(key);
    await animationFrame();
}

test("Ctrl and Shift click select bars, a plain click lets go", async () => {
    await mount();
    await contains(bar(1)).click({ ctrlKey: true });
    await contains(bar(3)).click({ shiftKey: true });
    expect(selected()).toEqual([1, 3]);
    expect(box).toHaveText(/2.*selected/s);
    expect(bar(1)).toHaveAttribute("aria-pressed", "true");
    expect(bar(2)).toHaveAttribute("aria-pressed", "false");
    expect(".o_popover").toHaveCount(0);
    await contains(bar(1)).click({ ctrlKey: true });
    expect(selected()).toEqual([3]);
    // Letting go on an empty day does not make something there.
    await contains(cells(3)).click(at(3, 2.5));
    expect(selected()).toEqual([]);
    expect(`${box}, .modal`).toHaveCount(0);
    await contains(bar(1)).click({ ctrlKey: true });
    await contains(bar(3)).click();
    expect(selected()).toEqual([]);
    expect(".o_pan_gantt_popover").toHaveCount(1);
});

test("delete what is selected, after one question", async () => {
    onRpc("shift", "unlink", ({ args }) => expect.step(args));
    await mount(`readonly="id == 3"`);
    for (const id of [1, 2, 3]) {
        await contains(bar(id)).click({ ctrlKey: true });
    }
    await contains(".o_pan_gantt_delete_selected").click();
    expect(".modal").toHaveText(/2 of the 3 records/);
    await contains(".modal .btn-primary, .modal .btn-danger").click();
    expect.verifySteps([[[1, 2]]]);
    expect(".o_pan_gantt_bar").toHaveCount(2);
    expect(box).toHaveCount(0);
});

test("a button for the selection is called on it, and is not in the header", async () => {
    mockService("action", { doActionButton: ({ name, resIds }) => expect.step([name, resIds]) });
    const button = `<header><button name="send" type="object" string="Send" display="selection"/></header>`;
    await mount(`delete="0"`, button);
    expect("button[name=send]").toHaveCount(0);
    await contains(bar(2)).click({ ctrlKey: true });
    await contains(`${box} button[name=send]`).click();
    expect.verifySteps([["send", [2]]]);
});

test("without anything to do with it there is no selection", async () => {
    await mount(`delete="0"`);
    await contains(bar(2)).click({ ctrlKey: true });
    expect(selected()).toEqual([]);
    expect(".o_pan_gantt_popover").toHaveCount(1);
});

test("a drag with Ctrl over days of several rows: one form, a record in each", async () => {
    onRpc("shift", "create", ({ args }) => expect.step(args[0]));
    await mount(NEW);
    await dragOver([2, 4.5], [3, 5.5]);
    expect(".o_pan_gantt_cell_selected").toHaveCount(4);
    expect(box).toHaveText(/4.*selected/s);
    await contains(".o_pan_gantt_add").click();
    expect(".o_multi_create_popover input:eq(0)").toHaveValue("8:00");
    await contains(".o_multi_create_popover .o_field_widget[name=name] input").edit("Fair");
    await contains(".o_multi_create_popover .btn-primary").click();
    await animationFrame();
    const make = (worker_id, day) => ({
        name: "Fair",
        worker_id,
        start: `2026-12-${day} 08:00:00`,
        stop: `2026-12-${day} 16:30:00`,
    });
    expect.verifySteps([[make(2, 25), make(2, 26), make(3, 25), make(3, 26)]]);
    expect(".o_pan_gantt_bar").toHaveCount(8);
    expect(`${box}, .o_pan_gantt_cell_selected`).toHaveCount(0);
});

test("a night of selected days ends a day later", async () => {
    onRpc("shift", "create", ({ args }) => expect.step(args[0].map(({ start, stop }) => [start, stop])));
    await mount(`multi_create_view="cells" day_start="22" day_stop="6"`);
    await contains(cells(3)).click({ ...at(3, 1.5), ctrlKey: true });
    await contains(".o_pan_gantt_add").click();
    await contains(".o_multi_create_popover .btn-primary").click();
    await animationFrame();
    expect.verifySteps([[["2026-12-22 22:00:00", "2026-12-23 06:00:00"]]]);
});

test("a part has the days and the bars in it, and Escape lets go", async () => {
    await mount(NEW);
    await dragOver([1, 0.2], [2, 1.5]);
    expect(selected()).toEqual([1, 3]);
    expect(".o_pan_gantt_cell_selected").toHaveCount(4);
    // Two bars to delete, four days to fill.
    expect(box).toHaveText(/2.*selected.*New \(4\)/s);
    await press("Escape");
    await animationFrame();
    expect(box).toHaveCount(0);
});

for (const [without, attributes] of [["a form", ""], ["the right to create", `${NEW} create="0"`]]) {
    test(`without ${without} a part has only the bars in it`, async () => {
        await mount(attributes);
        await dragOver([1, 0.2], [2, 1.5], "Shift");
        expect(".o_pan_gantt_bar_selected").toHaveCount(2);
        expect(".o_pan_gantt_cell_selected, .o_pan_gantt_add").toHaveCount(0);
    });
}

test("by keyboard: Ctrl and space select, Delete deletes what is selected", async () => {
    onRpc("shift", "unlink", ({ args }) => expect.step(args));
    await mount();
    queryFirst(bar(1)).focus();
    await press(["Control", " "]);
    await animationFrame();
    await press("ArrowRight");
    await animationFrame();
    await press(["Control", " "]);
    await animationFrame();
    expect(selected()).toEqual([1, 2]);
    await press("Delete");
    await animationFrame();
    await contains(".modal .btn-primary, .modal .btn-danger").click();
    expect.verifySteps([[[1, 2]]]);
});

test("a series asks what the delete is for", async () => {
    onRpc("shift", "unlink", ({ args, kwargs }) => expect.step([args[0], kwargs.context.scope]));
    await mount(`ask="scope" ask_if="id == 2"`);
    await contains(bar(1)).click({ ctrlKey: true });
    await contains(bar(2)).click({ ctrlKey: true });
    await contains(".o_pan_gantt_delete_selected").click();
    await contains(".modal input[value=later]").click();
    await contains(".modal .o_pan_gantt_choose").click();
    expect.verifySteps([[[1, 2], "later"]]);
    expect(server.loads).toHaveLength(2);
});

async function selectBars(...ids) {
    for (const id of ids) {
        await contains(bar(id)).click({ ctrlKey: true });
    }
}

const stepMany = (answer = true) =>
    onRpc("shift", "pan_gantt_write_many", function ({ args: [changes] }) {
        expect.step(changes.map(([id, vals]) => [id, vals]));
        for (const [id, { scope, ...vals }] of changes) {
            this.env.shift.write([id], vals);
        }
        return answer;
    });
const day = (day, times) => ({ start: `2026-12-${day} ${times[0]}:00:00`, stop: `2026-12-${day} ${times[1]}:00:00` });

test("a drag of one that is selected moves all of them, in one go, and they stay selected", async () => {
    stepMany({ message: "1 start too early", method: "move_along" });
    onRpc("shift", "move_along", ({ args }) => {
        expect.step(args);
        return false;
    });
    await mount(`ask="scope" ask_if="id == 3"`);
    await selectBars(1, 3);
    await dragTo(bar(1), at(1, 0.5), 1, 2.5);
    await drop(1, 2.5);
    await animationFrame();
    // Of a series only the one that is selected.
    expect.verifySteps([[[1, day(23, ["08", "16"])], [3, { ...day(24, ["08", "16"]), scope: "this" }]]]);
    expect(selected()).toEqual([1, 3]);
    await contains(".o_notification_buttons button").click();
    expect.verifySteps([[[1, 3]]]);
});

test("selected in one row they go to another one together", async () => {
    stepMany();
    await mount();
    await selectBars(1, 2);
    await dragTo(bar(1), at(1, 0.5), 2, 0.5);
    await drop(2, 0.5);
    await animationFrame();
    expect.verifySteps([[[1, { worker_id: 2 }], [2, { worker_id: 2 }]]]);
});

test("nothing moves when one of them cannot, or from several rows to one", async () => {
    stepMany();
    await mount(`readonly="id == 2"`);
    await selectBars(1, 2);
    await dragTo(bar(1), at(1, 0.5), 1, 1.5);
    await drop(1, 1.5);
    await animationFrame();
    expect(".o_notification:last").toHaveText(/1 of the 2 records cannot be moved/);
    await selectBars(2, 3);
    await dragTo(bar(1), at(1, 0.5), 3, 0.5);
    await drop(3, 0.5);
    await animationFrame();
    expect(".o_notification:last").toHaveText(/Records of several rows can only move in time/);
    expect(selected()).toEqual([1, 3]);
    expect.verifySteps([]);
});

test("a refused move puts all of them back", async () => {
    expect.errors(1);
    onRpc("shift", "pan_gantt_write_many", () => {
        throw makeServerError({ message: "Nothing is moved." });
    });
    await mount();
    const before = queryRect(bar(3)).left;
    await selectBars(1, 3);
    await dragTo(bar(1), at(1, 0.5), 1, 2.5);
    await drop(1, 2.5);
    await animationFrame();
    await animationFrame();
    expect.verifyErrors([/Nothing is moved/]);
    expect(queryRect(bar(3)).left).toBe(before);
    expect(selected()).toEqual([1, 3]);
});

test("a longer one that is selected is made longer by itself", async () => {
    onRpc("shift", "pan_gantt_write", ({ args }) => expect.step(args[0]));
    stepMany();
    await mount();
    await selectBars(1, 3);
    queryFirst(bar(1)).focus();
    await keyDown("Shift");
    await press("ArrowRight");
    await keyUp("Shift");
    await advanceTime(1000);
    expect.verifySteps([[1]]);
});
