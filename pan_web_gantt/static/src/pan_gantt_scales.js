// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { localization } from "@web/core/l10n/localization";

const { DateTime } = luxon;

export const HOUR = 3600000;
const QUARTER = HOUR / 4;
// A part of a shift shorter than this does not claim a half day of its own.
const SHORT_PART = 2 * HOUR;

/**
 * The scales, and how one behaves:
 * - unit: the period one screen shows;
 * - minWidth: the narrowest a column gets before the view scrolls sideways;
 * - days: records are drawn over whole (half) days, and move and are made by whole days.
 */
export const SCALES = {
    day: { unit: "day", minWidth: 40, days: false },
    week: { unit: "week", minWidth: 128, days: true },
    month: { unit: "month", minWidth: 30, days: true },
    year: { unit: "year", minWidth: 72, days: true },
};

function weekStart(date, first = localization.weekStart || 1) {
    const back = (date.weekday - first + 7) % 7;
    return date.startOf("day").minus({ days: back });
}

/** The period a scale shows around a date: start included, stop not. A week starts as in the language, or on firstDay. */
export function getPeriod(scale, date, firstDay) {
    if (scale === "week") {
        const start = weekStart(date, firstDay);
        return { start, stop: start.plus({ days: 7 }) };
    }
    const start = date.startOf(SCALES[scale].unit);
    return { start, stop: start.plus({ [`${SCALES[scale].unit}s`]: 1 }) };
}

/** The columns of a period. A day has 23 or 25 hours when the clock changes, so columns differ in length. */
export function getColumns(scale, { start, stop }) {
    const columns = [];
    const today = DateTime.local().startOf("day").toMillis();
    if (scale === "day") {
        // In absolute time: hour after hour, also when the clock jumps.
        for (let ms = start.toMillis(); ms < stop.toMillis(); ms += HOUR) {
            const date = DateTime.fromMillis(ms, { zone: start.zone });
            columns.push({ start: ms, stop: ms + HOUR, date, title: date.toFormat("H") });
        }
        return columns;
    }
    const step = scale === "year" ? "months" : "days";
    for (let date = start; date < stop; date = date.plus({ [step]: 1 })) {
        const next = date.plus({ [step]: 1 });
        const column = { start: date.toMillis(), stop: next.toMillis(), date };
        if (scale === "year") {
            column.title = date.toFormat("LLL");
        } else {
            column.title = date.toFormat("d");
            column.subtitle = date.toFormat("ccc");
            column.noon = date.set({ hour: 12 }).toMillis();
            column.isToday = column.start === today;
            column.isWeekend = date.weekday > 5;
        }
        columns.push(column);
    }
    return columns;
}

/** Index of the column a moment is in, limited to the columns there are. */
export function columnAt(columns, ms) {
    let low = 0;
    let high = columns.length - 1;
    while (low < high) {
        const middle = (low + high + 1) >> 1;
        if (columns[middle].start <= ms) {
            low = middle;
        } else {
            high = middle - 1;
        }
    }
    return low;
}

/** A moment as a number of columns from the left, by the clock. */
export function toPosition(columns, ms) {
    const index = columnAt(columns, ms);
    const { start, stop } = columns[index];
    return index + Math.max(0, Math.min(1, (ms - start) / (stop - start)));
}

/** The moment at a position, the other way around. */
export function toMoment(columns, position) {
    const index = Math.max(0, Math.min(columns.length - 1, Math.floor(position)));
    const { start, stop } = columns[index];
    return Math.round(start + Math.max(0, Math.min(1, position - index)) * (stop - start));
}

/**
 * Where a record is drawn: from and to, in columns. In a day and a year that is its time. In a week it fills the half
 * days it is in, and in a month the days, so that a shift of four hours can still be read and grabbed.
 */
export function getExtent(scale, columns, start, stop) {
    const first = columns[0].start;
    const last = columns[columns.length - 1].stop;
    const from = Math.max(start, first);
    const to = Math.min(stop, last);
    if (scale === "month") {
        let a = columnAt(columns, from);
        let b = columnAt(columns, Math.max(from, to - 1));
        if (stop - start < 24 * HOUR && b > a) {
            // A night belongs to the day it starts on.
            b = a;
            if (start < first) {
                a = b = 0;
            }
        }
        return [a, b + 1];
    }
    if (scale === "week") {
        const half = (ms) => {
            const index = columnAt(columns, ms);
            return index * 2 + (ms >= columns[index].noon ? 1 : 0);
        };
        const edges = (unit) => {
            const column = columns[unit >> 1];
            return unit % 2 ? [column.noon, column.stop] : [column.start, column.noon];
        };
        const inside = (unit) => Math.min(to, edges(unit)[1]) - Math.max(from, edges(unit)[0]);
        let a = half(from);
        let b = half(Math.max(from, to - 1));
        while (a < b && inside(a) < SHORT_PART && inside(a) < inside(b)) {
            a++;
        }
        while (b > a && inside(b) < SHORT_PART) {
            b--;
        }
        return [a / 2, (b + 1) / 2];
    }
    const a = toPosition(columns, from);
    return [a, Math.max(toPosition(columns, to), a)];
}

/** What a drag over some columns means in time: a step the user can aim at. */
export function snap(scale, columns, delta, resize = false) {
    if (scale === "day") {
        return { ms: Math.round((delta * HOUR) / QUARTER) * QUARTER };
    }
    if (scale === "week" && resize) {
        return { ms: Math.round(delta * 24) * HOUR };
    }
    if (scale === "year") {
        return { days: Math.round((delta * (columns[11].stop - columns[0].start)) / columns.length / (24 * HOUR)) };
    }
    return { days: Math.round(delta) };
}

/** Moves a moment by what snap() gave. Days keep the time on the clock, also over the night it changes. */
export function shift(ms, { ms: milliseconds, days }) {
    return days === undefined ? ms + milliseconds : DateTime.fromMillis(ms).plus({ days }).toMillis();
}

/**
 * Puts bars that overlap below each other: sets bar.lane, the first line that is free, and returns how many lines
 * there are. Bars come sorted by their left side.
 */
export function stack(bars) {
    const ends = [];
    for (const bar of bars) {
        let lane = ends.findIndex((end) => end <= bar.left + 1e-6);
        if (lane === -1) {
            lane = ends.length;
        }
        ends[lane] = Math.max(bar.right, bar.left + 1e-3);
        bar.lane = lane;
    }
    return ends.length;
}

/** The part of a record's amount that falls between two moments, spread evenly over its length. */
export function share(amount, start, stop, from, to) {
    if (stop <= start) {
        return start >= from && start < to ? amount : 0;
    }
    return (amount * Math.max(0, Math.min(stop, to) - Math.max(start, from))) / (stop - start);
}
