// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { expect, test } from "@odoo/hoot";
import { click, edit, hover, press, queryFirst, queryRect } from "@odoo/hoot-dom";
import { advanceTime, animationFrame } from "@odoo/hoot-mock";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import { bar, cells, mount, setupShifts, Shift } from "./pan_gantt_helpers";

setupShifts();

const scissors = ".o_pan_gantt_scissors";
/** Rests the mouse on a bar, this far along it. */
async function rest(id, part) {
    const { width, height } = queryRect(bar(id));
    await hover(bar(id), { relative: true, position: { x: width * part, y: height / 2 } });
    await animationFrame();
}
const long = () => Object.assign(Shift._records[1], { start: "2026-12-21 08:00:00", stop: "2026-12-23 16:00:00" });
const stepSplit = () =>
    onRpc("shift", "pan_gantt_split", ({ args }) => {
        expect.step(args.slice(0, 3));
        return [9];
    });

test.tags("desktop");
test("in a week the scissors cut between two days, the one nearest to the mouse", async () => {
    long();
    stepSplit();
    await mount(`split="1"`);
    await rest(2, 0.4);
    expect(scissors).toHaveAttribute("title", /Split: .*22/);
    await rest(2, 0.8);
    expect(scissors).toHaveAttribute("title", /Split: .*23/);
    await contains(scissors).click();
    expect.verifySteps([[[2], { stop: "2026-12-23 00:00:00" }, { start: "2026-12-23 00:00:00" }]]);
    expect(scissors).toHaveCount(0);
    expect(".o_popover, .modal").toHaveCount(0);
});

test.tags("desktop");
test("a record of one day has no change of day to cut at", async () => {
    await mount(`split="1"`);
    await rest(1, 0.5);
    expect(scissors).toHaveCount(0);
});

test.tags("desktop");
test("in a day the scissors cut at a quarter of an hour", async () => {
    stepSplit();
    await mount(`split="1" default_scale="day"`);
    await rest(3, 0.5 + 0.1 / 8);
    expect(scissors).toHaveAttribute("title", "Split: 12:00");
    await contains(scissors).click();
    expect.verifySteps([[[3], { stop: "2026-12-22 12:00:00" }, { start: "2026-12-22 12:00:00" }]]);
});

test.tags("desktop");
test("the scissors go away when the mouse leaves the bar", async () => {
    long();
    await mount(`split="1"`);
    await rest(2, 0.5);
    expect(scissors).toHaveCount(1);
    await hover(cells(3));
    await advanceTime(100);
    expect(scissors).toHaveCount(1);
    await advanceTime(500);
    expect(scissors).toHaveCount(0);
});

for (const attributes of ["", `split="1" readonly="id == 2"`, `split="1" fixed_length="1"`, `split="1" create="0"`]) {
    test.tags("desktop");
    test(`no scissors with ${attributes || "no attribute"}`, async () => {
        long();
        await mount(attributes);
        await rest(2, 0.5);
        expect(scissors).toHaveCount(0);
    });
}

test("in the details: Split asks when, in the middle to begin with", async () => {
    stepSplit();
    await mount(`split="1"`);
    await contains(bar(1)).click();
    await contains(".o_pan_gantt_split").click();
    expect(".modal .o_datetime_input").toHaveValue(/12\/21\/2026 12:00/);
    await contains(".modal .o_pan_gantt_split_here").click();
    expect.verifySteps([[[1], { stop: "2026-12-21 12:00:00" }, { start: "2026-12-21 12:00:00" }]]);
});

test("the key S, and no cut outside the record", async () => {
    stepSplit();
    await mount(`split="1"`);
    queryFirst(bar(1)).focus();
    await press("s");
    await animationFrame();
    await contains(".modal .o_datetime_input").edit("12/21/2026 18:00:00");
    expect(".modal .o_pan_gantt_split_here").toHaveAttribute("disabled");
    await contains(".modal .o_datetime_input").edit("12/21/2026 10:30:00");
    await contains(".modal .o_pan_gantt_split_here").click();
    expect.verifySteps([[[1], { stop: "2026-12-21 10:30:00" }, { start: "2026-12-21 10:30:00" }]]);
});

test("a cut without a time does nothing", async () => {
    stepSplit();
    await mount(`split="1"`);
    queryFirst(bar(1)).focus();
    await press("s");
    await animationFrame();
    await contains(".modal .o_datetime_input").click();
    await edit("");
    // From the input straight to the button: it is not grey yet.
    await click(".modal .o_pan_gantt_split_here");
    await animationFrame();
    expect(".modal .o_pan_gantt_split_here").toHaveAttribute("disabled");
    expect.verifySteps([]);
});
