// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { describe, expect, test } from "@odoo/hoot";
import { click, queryAllAttributes } from "@odoo/hoot-dom";
import { animationFrame, Deferred } from "@odoo/hoot-mock";
import { contains, onRpc, toggleMenuItem, toggleSearchBarMenu } from "@web/../tests/web_test_helpers";
import { mount, server, setupShifts, Shift } from "./pan_gantt_helpers";

describe.current.tags("desktop");
setupShifts();

/** Holds every read from now on; each is let go, or made to fail, by its number. */
function hold() {
    const held = [];
    onRpc("pan_gantt_load", () => {
        const read = new Deferred();
        held.push(read);
        return read;
    });
    return {
        held,
        async release(index) {
            held[index].resolve();
            await animationFrame();
            await animationFrame();
        },
        async fail(index) {
            held[index].reject(new Error("no answer"));
            await animationFrame();
            await animationFrame();
        },
    };
}

const next = async () => {
    await click(".o_pan_gantt_next");
    await animationFrame();
};
const today = async () => {
    await click(".o_pan_gantt_today");
    await animationFrame();
};
const filter = async (name = "Sent ones") => {
    await toggleSearchBarMenu();
    await toggleMenuItem(name);
};
const scale = async (name) => {
    await contains(".scale_button_selection").click();
    await contains(`.o_scale_button_${name}`).click();
};
const shown = () => queryAllAttributes(".o_pan_gantt_bar", "data-id").map(Number).sort();
const open = () => mount("", undefined, { searchViewId: undefined, searchViewArch: Shift._views.search });

/** Lets all reads go, the last one first or last. */
async function releaseAll(reads, isLastFirst) {
    const order = reads.held.map((_, index) => index);
    for (const index of isLastFirst ? order.reverse() : order) {
        await reads.release(index);
    }
}

for (const isLastFirst of [false, true]) {
    const how = isLastFirst ? "the last read is back first" : "the reads are back in order";

    test(`Next while a filter loads: both, ${how}`, async () => {
        await open();
        const reads = hold();
        await filter();
        await next();
        expect(reads.held).toHaveLength(2);
        await releaseAll(reads, isLastFirst);
        expect(".o_pan_gantt_title").toHaveText("December 2026 - January 2027Week 53");
        expect(".o_facet_value:last").toHaveText("Sent ones");
        expect(shown()).toEqual([]);
        // Back again: the filter is still on, and the screen still follows.
        await today();
        await reads.release(2);
        expect(".o_pan_gantt_title").toHaveText("December 2026Week 52");
        expect(shown()).toEqual([2, 3]);
    });

    test(`a filter while Next loads: both, ${how}`, async () => {
        await open();
        const reads = hold();
        await next();
        await filter();
        await releaseAll(reads, isLastFirst);
        expect(".o_pan_gantt_title").toHaveText("December 2026 - January 2027Week 53");
        expect(".o_facet_value:last").toHaveText("Sent ones");
        expect(shown()).toEqual([]);
    });

    test(`a scale while Next loads: both, ${how}`, async () => {
        await open();
        const reads = hold();
        await next();
        await scale("day");
        await releaseAll(reads, isLastFirst);
        expect(server.loads.at(isLastFirst ? 1 : -1)).toBe("2026-12-29 2026-12-29 worker_id");
        expect(".scale_button_selection").toHaveText("Day");
        expect(".o_pan_gantt_title").toHaveText("Tuesday, December 29, 2026");
    });

    test(`group by while Next loads: both, ${how}`, async () => {
        await open();
        const reads = hold();
        await next();
        await filter("By state");
        await releaseAll(reads, isLastFirst);
        expect(server.loads.at(isLastFirst ? 1 : -1)).toBe("2026-12-28 2027-01-03 state");
        expect(".o_pan_gantt_title").toHaveText("December 2026 - January 2027Week 53");
        expect(".o_pan_gantt_row").toHaveCount(0);
    });
}

test("Next twice goes two weeks on, also when the first is still loading", async () => {
    await open();
    const reads = hold();
    await next();
    await next();
    await releaseAll(reads);
    expect(server.loads.at(-1)).toBe("2027-01-04 2027-01-10 worker_id");
    expect(".o_pan_gantt_title").toHaveText("January 2027Week 1");
});

test("a read that fails leaves what was there, and the next one starts from that", async () => {
    expect.errors(1);
    await open();
    const reads = hold();
    await next();
    await reads.fail(0);
    expect.verifyErrors([/no answer/]);
    expect(".o_pan_gantt_title").toHaveText("December 2026Week 52");
    expect(shown()).toEqual([1, 2, 3, 4]);
    await next();
    await reads.release(1);
    expect(server.loads.at(-1)).toBe("2026-12-28 2027-01-03 worker_id");
    expect(".o_pan_gantt_title").toHaveText("December 2026 - January 2027Week 53");
});

test("a filter that cannot be read: the timeline stays, and Next has the filter", async () => {
    expect.errors(1);
    await open();
    const reads = hold();
    await filter();
    await reads.fail(0);
    expect.verifyErrors([/no answer/]);
    expect(".o_pan_gantt_title").toHaveText("December 2026Week 52");
    await scale("month");
    await reads.release(1);
    expect(".scale_button_selection").toHaveText("Month");
    expect(shown()).toEqual([2, 3]);
});

test("a read that was overtaken may fail: nobody hears of it", async () => {
    await open();
    const reads = hold();
    await filter();
    await next();
    await reads.fail(0);
    await reads.release(1);
    expect(".o_pan_gantt_title").toHaveText("December 2026 - January 2027Week 53");
    expect(".o_facet_value:last").toHaveText("Sent ones");
});

test("a header button works again after its read was overtaken", async () => {
    onRpc("shift", "action_copy", () => {
        expect.step("copy");
        return false;
    });
    await mount("", `<header><button name="action_copy" type="object" string="Copy"/></header><field name="name"/>`);
    const reads = hold();
    await click("button[name=action_copy]");
    await animationFrame();
    await animationFrame();
    await next();
    await releaseAll(reads);
    await click("button[name=action_copy]");
    await animationFrame();
    expect.verifySteps(["copy", "copy"]);
});
