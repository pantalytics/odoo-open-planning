// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { expect, test } from "@odoo/hoot";
import { manuallyDispatchProgrammaticEvent, queryAllTexts } from "@odoo/hoot-dom";
import { mockDate } from "@odoo/hoot-mock";
import { page } from "@pan_web_gantt/pan_gantt_memory";
import { browser } from "@web/core/browser/browser";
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

test("with a day to start on, the scale is kept but not a period of one's own", async () => {
    const start = { context: { initial_date: "2027-02-10 09:00:00" } };
    await mount();
    await choose("period");
    await range("12/22/2026", "12/24/2026");
    await contains(".modal .o_pan_gantt_apply").click();
    await mount("", undefined, start);
    expect(server.loads.at(-1)).toBe("2027-02-08 2027-02-14 worker_id");
    // It is still there where no day is asked.
    await mount();
    expect(server.loads.at(-1)).toBe("2026-12-22 2026-12-24 worker_id");
    for (const [scale, days] of [["day", "2027-02-10 2027-02-10"], ["month", "2027-02-01 2027-02-28"]]) {
        await choose(scale);
        await mount("", undefined, start);
        expect(server.loads.at(-1)).toBe(`${days} worker_id`);
        await mount();
    }
});

test("a period says what is wrong with it", async () => {
    await mount();
    await choose("period");
    await range("12/22/2026", "12/21/2026");
    expect(".modal .text-danger").toHaveText("The last day is before the first.");
    await range("12/22/2026", "12/23/2028");
    expect(".modal .text-danger").toHaveText("Two years at most.");
    await range("12/22/2026", "12/24/2026");
    expect(".modal .text-danger").toHaveCount(0);
});

test("Back in the browser and F5 open on the same period, a menu on today", async () => {
    const globalState = { pan_gantt: { scale: "month", date: "2027-02-10T09:00:00.000+00:00", range: null } };
    page.isNew = false;
    await mount("", undefined, { globalState });
    expect(server.loads.at(-1)).toBe("2027-02-01 2027-02-28 worker_id");
    // F5: the page goes, and the first timeline after it is the same one.
    await manuallyDispatchProgrammaticEvent(window, "pagehide");
    page.isNew = true;
    browser.localStorage.clear();
    await mount();
    expect(server.loads.at(-1)).toBe("2027-02-01 2027-02-28 worker_id");
    await mount();
    expect(server.loads.at(-1)).toBe("2026-12-21 2026-12-27 worker_id");
    // The first timeline of a page that was loaded somewhere else is not the one of before.
    page.isNew = true;
    const last = JSON.parse(browser.sessionStorage.getItem("pan_gantt.last"));
    browser.sessionStorage.setItem("pan_gantt.last", JSON.stringify({ ...last, path: "/odoo/else" }));
    await mount();
    expect(server.loads.at(-1)).toBe("2026-12-21 2026-12-27 worker_id");
});

test("only a period somebody went to is kept: a tab that was open for weeks opens on today", async () => {
    const reload = async () => {
        await manuallyDispatchProgrammaticEvent(window, "pagehide");
        page.isNew = true;
        await mount();
        return server.loads.at(-1);
    };
    page.isNew = false;
    await mount();
    mockDate("2027-01-13 12:00:00");
    expect(await reload()).toBe("2027-01-11 2027-01-17 worker_id");
    // There and back again, or Today, is today.
    await contains(".o_pan_gantt_next:last").click();
    await contains(".o_pan_gantt_today:last").click();
    mockDate("2027-01-27 12:00:00");
    expect(await reload()).toBe("2027-01-25 2027-01-31 worker_id");
    await contains(".o_pan_gantt_next:last").click();
    mockDate("2027-02-24 12:00:00");
    expect(await reload()).toBe("2027-02-01 2027-02-07 worker_id");
});
