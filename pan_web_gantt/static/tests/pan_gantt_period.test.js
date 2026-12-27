// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { expect, test } from "@odoo/hoot";
import { queryAllTexts } from "@odoo/hoot-dom";
import { contains, getMockEnv } from "@web/../tests/web_test_helpers";
import { bar, mount, server, setupShifts } from "./pan_gantt_helpers";

setupShifts();

async function choose(scale) {
    await contains(".scale_button_selection").click();
    await contains(`.o_scale_button_${scale}`).click();
}

async function range(from, to) {
    await contains(".modal .o_datetime_input:eq(0)").edit(from, { confirm: "blur" });
    await contains(".modal .o_datetime_input:eq(1)").edit(to, { confirm: "blur" });
}

test("a quarter: its weeks, and to the next one", async () => {
    await mount();
    await choose("quarter");
    expect(".o_pan_gantt_title").toHaveText("Q4 2026");
    expect(queryAllTexts(".o_pan_gantt_head .o_pan_gantt_subtitle").slice(0, 2)).toEqual(["W40", "W41"]);
    expect(".o_pan_gantt_bar").toHaveCount(4);
    await contains(".o_pan_gantt_next").click();
    expect(".o_pan_gantt_title").toHaveText("Q1 2027");
    expect(server.loads.slice(1)).toEqual(["2026-09-28 2027-01-03 worker_id", "2026-12-28 2027-04-04 worker_id"]);
});

test("a period of one's own: chosen, moved by its length, and there again when the view opens", async () => {
    await mount();
    await choose("period");
    expect(".modal .o_datetime_input:eq(0)").toHaveValue("12/21/2026");
    expect(".modal .o_datetime_input:eq(1)").toHaveValue("12/27/2026");
    await range("12/22/2026", "12/24/2026");
    await contains(".modal .o_pan_gantt_apply").click();
    const { isSmall } = getMockEnv();
    expect(".o_pan_gantt_title").toHaveText(isSmall ? "12/22 - 12/24" : "Dec 22 - Dec 24, 2026");
    expect(".scale_button_selection").toHaveText(isSmall ? "Custom" : "Custom Range");
    expect(bar(3)).toHaveCount(1);
    expect(bar(1)).toHaveCount(0);
    await contains(".o_pan_gantt_next").click();
    await contains(".o_pan_gantt_today").click();
    expect(server.loads.slice(1)).toEqual([
        "2026-12-22 2026-12-24 worker_id",
        "2026-12-25 2026-12-27 worker_id",
        "2026-12-22 2026-12-24 worker_id",
    ]);
    await mount();
    expect(server.loads.at(-1)).toBe("2026-12-22 2026-12-24 worker_id");
    await choose("month");
    expect(server.loads.at(-1)).toBe("2026-12-01 2026-12-31 worker_id");
});

test("a period does not end before it starts, and has two years at most", async () => {
    await mount();
    await choose("period");
    await range("12/22/2026", "12/21/2026");
    expect(".modal .o_pan_gantt_apply").toHaveAttribute("disabled");
    await range("12/22/2026", "12/23/2028");
    expect(".modal .o_pan_gantt_apply").toHaveAttribute("disabled");
    await range("12/22/2026", "12/22/2028");
    expect(".modal .o_pan_gantt_apply").not.toHaveAttribute("disabled");
});
