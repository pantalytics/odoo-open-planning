// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { destroy, expect, test } from "@odoo/hoot";
import { press, queryAll, queryAllAttributes, queryFirst, queryRect } from "@odoo/hoot-dom";
import { advanceTime, animationFrame } from "@odoo/hoot-mock";
import { onRpc, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { localization } from "@web/core/l10n/localization";
import { bar, mount, server, setupShifts } from "./pan_gantt_helpers";

setupShifts();

test("a screen reader hears what the rows, the days and closed time are", async () => {
    await mount(`capacity="hours"`);
    expect("[role=grid]").toHaveAttribute("aria-rowcount", "6");
    expect(queryAllAttributes("[role=grid] [role=row]", "aria-rowindex")).toEqual(["1", "2", "3", "4", "5", "6"]);
    expect("[role=columnheader]:eq(1)").toHaveAttribute("aria-label", "Monday, December 21");
    expect("[role=columnheader]:eq(0)").toHaveAttribute("aria-label", "Worker");
    expect(".o_pan_gantt_closed_reason").toHaveAttribute("role", "img");
    expect(".o_pan_gantt_closed_reason").toHaveAttribute("aria-label", "Holiday");
    const help = queryFirst("[role=grid]").getAttribute("aria-describedby");
    expect(document.getElementById(help).textContent).toMatch(/Arrow keys/);
    // A row is in a group of rows, and a bar in a cell.
    expect(queryAll("[role=rowgroup] > [role=row] > [role=gridcell] > .o_pan_gantt_bar[role=button]")).toHaveLength(4);
});

test.tags("desktop");
test("a move by keyboard is said, as the focus stays on the bar", async () => {
    await mount();
    expect(".o_pan_gantt_spoken").toHaveText("");
    queryFirst(bar(1)).focus();
    await press(["Control", "ArrowDown"]);
    await animationFrame();
    expect(".o_pan_gantt_spoken").toHaveText("8:00 - 16:00, Bob");
    await advanceTime(1000);
});

test.tags("desktop");
test("a move by keyboard is saved also when somebody leaves right after it", async () => {
    onRpc("shift", "pan_gantt_write", ({ args }) => expect.step(args.slice(0, 2)));
    const view = await mount();
    queryFirst(bar(1)).focus();
    await press(["Control", "ArrowDown"]);
    destroy(view);
    await animationFrame();
    expect.verifySteps([[[1], { worker_id: 2 }]]);
});

test.tags("desktop");
test("from right to left the days, the bars and the keys turn around", async () => {
    await mount();
    patchWithCleanup(localization, { direction: "rtl" });
    queryFirst(".o_pan_gantt").parentElement.style.direction = "rtl";
    const [monday, tuesday] = queryAll(".o_pan_gantt_head .o_pan_gantt_column").map((el) => el.getBoundingClientRect());
    expect(monday.left).toBeGreaterThan(tuesday.left);
    expect(Math.abs(queryRect(bar(1)).right - monday.right)).toBeLessThan(2);
    queryFirst(bar(1)).focus();
    // Left is later.
    await press("ArrowLeft");
    await animationFrame();
    expect(bar(2)).toBeFocused();
});

test("on paper every row is there, before the browser makes its pages", async () => {
    server.extra.rows = Array.from({ length: 200 }, (_, index) => ({ id: index + 1, name: `W${index}` }));
    await mount();
    await animationFrame();
    const onScreen = queryAll(".o_pan_gantt_row").length;
    expect(onScreen).toBeLessThan(200);
    window.dispatchEvent(new Event("beforeprint"));
    // No frame: only what a browser still does before it prints.
    for (let step = 0; step < 60; step++) {
        await Promise.resolve();
    }
    expect(document.querySelector(".o_pan_gantt_scroller").querySelectorAll(".o_pan_gantt_row")).toHaveLength(201);
    window.dispatchEvent(new Event("afterprint"));
    await animationFrame();
    expect(".o_pan_gantt_row").toHaveCount(onScreen);
});
