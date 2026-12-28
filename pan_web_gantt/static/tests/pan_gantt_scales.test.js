// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { beforeEach, describe, expect, test } from "@odoo/hoot";
import { mockDate, mockTimeZone } from "@odoo/hoot-mock";
import { makeMockEnv, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { localization } from "@web/core/l10n/localization";
import {
    getColumns,
    getExtent,
    getGrid,
    getPeriod,
    HOUR,
    share,
    shift,
    snap,
    stack,
    toMoment,
    toPosition,
} from "@pan_web_gantt/pan_gantt_scales";

const { DateTime } = luxon;

describe.current.tags("headless");
beforeEach(() => makeMockEnv());

const ms = (text) => DateTime.fromISO(text).toMillis();

function grid(scale, day) {
    return getColumns(scale, getPeriod(scale, DateTime.fromISO(day)));
}

test("a week starts on the day of the user's language", () => {
    patchWithCleanup(localization, { weekStart: 1 });
    expect(getPeriod("week", DateTime.fromISO("2026-12-26")).start.toISODate()).toBe("2026-12-21");
    patchWithCleanup(localization, { weekStart: 7 });
    expect(getPeriod("week", DateTime.fromISO("2026-12-26")).start.toISODate()).toBe("2026-12-20");
    expect(getPeriod("week", DateTime.fromISO("2026-12-20")).start.toISODate()).toBe("2026-12-20");
});

test("columns of every scale", () => {
    mockDate("2026-02-10 10:00:00");
    expect(grid("day", "2026-02-10")).toHaveLength(24);
    expect(grid("week", "2026-02-10")).toHaveLength(7);
    expect(grid("month", "2026-02-10")).toHaveLength(28);
    expect(grid("year", "2026-02-10")).toHaveLength(12);
    expect(grid("month", "2026-02-10").filter((column) => column.isToday)).toHaveLength(1);
});

test("a day in which the clock changes has 23 or 25 hours", () => {
    mockTimeZone("Europe/Amsterdam");
    expect(grid("day", "2026-03-29")).toHaveLength(23);
    expect(grid("day", "2026-10-25")).toHaveLength(25);
    // 8:00 stands under 8, not under 9 or 7.
    const columns = grid("day", "2026-03-29");
    expect(columns[toPosition(columns, ms("2026-03-29T08:00"))].title).toBe("8");
});

test("positions and moments are each other's inverse", () => {
    const columns = grid("week", "2026-12-22");
    const moment = ms("2026-12-23T18:00");
    expect(toMoment(columns, toPosition(columns, moment))).toBe(moment);
    expect(toPosition(columns, ms("2020-01-01"))).toBe(0);
    expect(toPosition(columns, ms("2030-01-01"))).toBe(7);
});

test("in a week a shift fills the half days it is in", () => {
    patchWithCleanup(localization, { weekStart: 1 });
    const columns = grid("week", "2026-12-22"); // Monday the 21st is column 0
    const extent = (a, b) => getExtent("week", columns, ms(a), ms(b));
    expect(extent("2026-12-21T08:00", "2026-12-21T17:00")).toEqual([0, 1]);
    expect(extent("2026-12-21T08:00", "2026-12-21T12:00")).toEqual([0, 0.5]);
    expect(extent("2026-12-21T14:00", "2026-12-21T22:00")).toEqual([0.5, 1]);
    expect(extent("2026-12-21T07:00", "2026-12-21T12:30")).toEqual([0, 0.5]);
    expect(extent("2026-12-21T22:00", "2026-12-22T06:00")).toEqual([0.5, 1.5]);
    expect(extent("2026-12-21T17:00", "2026-12-22T01:00")).toEqual([0.5, 1]);
    expect(extent("2026-12-19T08:00", "2026-12-30T08:00")).toEqual([0, 7]);
    expect(extent("2026-12-21T09:00", "2026-12-21T09:00")).toEqual([0, 0.5]);
});

test("in a month a night belongs to the day it starts on", () => {
    const columns = grid("month", "2026-12-01");
    const extent = (a, b) => getExtent("month", columns, ms(a), ms(b));
    expect(extent("2026-12-03T22:00", "2026-12-04T06:00")).toEqual([2, 3]);
    expect(extent("2026-12-03T08:00", "2026-12-05T17:00")).toEqual([2, 5]);
    expect(extent("2026-12-31T22:00", "2027-01-01T06:00")).toEqual([30, 31]);
    expect(extent("2026-11-30T22:00", "2026-12-01T06:00")).toEqual([0, 1]);
});

test("a move by days keeps the time on the clock over the clock change", () => {
    mockTimeZone("Europe/Amsterdam");
    const start = ms("2026-10-24T08:00");
    const moved = shift(start, { days: 1 });
    expect(DateTime.fromMillis(moved).toFormat("yyyy-MM-dd HH:mm")).toBe("2026-10-25 08:00");
    expect((moved - start) / HOUR).toBe(25);
    expect(shift(start, { ms: HOUR }) - start).toBe(HOUR);
});

test("steps: a quarter in a day, a day or an hour in a week, days in a month and a year", () => {
    expect(snap("day", grid("day", "2026-12-21"), 1.1)).toEqual({ ms: HOUR });
    expect(snap("week", grid("week", "2026-12-21"), 1.4)).toEqual({ days: 1 });
    expect(snap("week", grid("week", "2026-12-21"), 2.2 / 24, true)).toEqual({ ms: 2 * HOUR });
    expect(snap("month", grid("month", "2026-12-21"), -1.6, true)).toEqual({ days: -2 });
    expect(snap("year", grid("year", "2026-12-21"), 1)).toEqual({ days: 30 });
});

test("bars that overlap go below each other, bars that touch do not", () => {
    const bars = [
        { left: 0, right: 2 },
        { left: 1, right: 3 },
        { left: 2, right: 4 },
        { left: 3, right: 5 },
    ];
    expect(stack(bars)).toBe(2);
    expect(bars.map((bar) => bar.lane)).toEqual([0, 1, 0, 1]);
    expect(stack([])).toBe(0);
});

test("hours are spread over the time of the record", () => {
    expect(share(8, 0, 10, 0, 10)).toBe(8);
    expect(share(8, 0, 10, 5, 20)).toBe(4);
    expect(share(8, 0, 10, 20, 30)).toBe(0);
    expect(share(8, 5, 5, 0, 10)).toBe(8);
});

test("a quarter shows the whole weeks it is in, a week per column", () => {
    patchWithCleanup(localization, { weekStart: 1 });
    mockTimeZone("Europe/Amsterdam");
    const { start, stop } = getPeriod("quarter", DateTime.fromISO("2026-11-10"));
    expect([start.toISODate(), stop.toISODate()]).toEqual(["2026-09-28", "2027-01-04"]);
    const columns = getColumns("quarter", { start, stop });
    expect(columns).toHaveLength(14);
    expect(columns.every(({ days }) => days === 7)).toBe(true);
    // The week the clock changes in has an hour more; its days are still a seventh.
    const extent = (a, b) => getExtent("quarter", columns, ms(a), ms(b)).map((position) => Math.round(position * 7));
    expect(extent("2026-10-24T09:00", "2026-10-25T17:00")).toEqual([26, 28]);
    expect(extent("2026-10-26T22:00", "2026-10-27T06:00")).toEqual([28, 29]);
    expect(extent("2026-01-01T22:00", "2027-10-27T06:00")).toEqual([0, 98]);
    expect(snap("quarter", columns, 2 / 7)).toEqual({ days: 2 });
});

test("a period of one's own is drawn as the scale that fits its length", () => {
    const period = (from, to) => getPeriod("period", null, 1, [from, to].map((day) => DateTime.fromISO(day)));
    const gridOf = (from, to) => getGrid("period", period(from, to));
    expect(gridOf("2026-12-03", "2026-12-03")).toBe("day");
    expect(gridOf("2026-12-03", "2026-12-16")).toBe("week");
    expect(gridOf("2026-12-03", "2026-12-17")).toBe("month");
    expect(gridOf("2026-12-03", "2027-03-10")).toBe("quarter");
    expect(gridOf("2026-12-03", "2027-12-03")).toBe("year");
    const quarter = getColumns("quarter", period("2026-12-03", "2027-03-10"));
    expect(quarter.at(-1).days).toBe(7);
    expect(getColumns("quarter", period("2026-12-03", "2027-03-12")).at(-1).days).toBe(2);
    const year = getColumns("year", period("2026-12-03", "2027-12-03"));
    expect(year).toHaveLength(13);
    expect(year.map(({ stop }) => stop).slice(0, -1)).toEqual(year.map(({ start }) => start).slice(1));
});
