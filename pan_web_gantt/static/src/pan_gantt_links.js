// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { BAR_HEIGHT } from "./pan_gantt_data";

const REACH = 5; // pixels around a line that count as on it
const CROSS = 18; // pixels along the line from the mouse to the cross: a click where the mouse is stays a click
const HALF = (BAR_HEIGHT - 3) / 2;

const middle = ({ row, lane }) => row.top + row.barTop + lane * BAR_HEIGHT + HALF;

/**
 * A line between two bars as a corner, of which some borders are drawn: left and right in columns, both moved some
 * pixels, top and bottom in pixels.
 */
export function getCorner({ from, to, isLate }) {
    const [a, b] = [middle(from), middle(to)];
    const classes = [b >= a ? "o_pan_gantt_link_down" : "o_pan_gantt_link_up"];
    isLate && classes.push("o_pan_gantt_link_late");
    const corner = { classes, end: b, top: Math.min(a, b), bottom: Math.max(a, b), side: "start", hasFoot: true };
    if (to.left >= from.right - 1e-6) {
        // Out of the end of the one, into the start of the other.
        classes.push("o_pan_gantt_link_on");
        Object.assign(corner, { left: from.right, right: to.left, offset: -8 });
        if (a === b && to.left - from.right < 1e-6) {
            // One right after the other: the bars leave no room between them, so just under them.
            corner.bottom += HALF + 4;
        }
    } else if (to.right <= from.left + 1e-6) {
        classes.push("o_pan_gantt_link_back");
        Object.assign(corner, { left: to.right, right: from.left, offset: 0, side: "end" });
    } else {
        // They are above each other: straight from the one to the other.
        classes.push("o_pan_gantt_link_over");
        const left = Math.min(Math.max(from.left, to.left), from.right);
        Object.assign(corner, { left, right: left, offset: 8, hasFoot: false });
        corner.top += HALF;
        corner.bottom -= HALF;
    }
    return corner;
}

/** Where the cross of a line comes when the mouse, in pixels on the grid, is on that line; null when it is not. */
export function getCross(corner, columnWidth, { x, y }) {
    const { left, right, top, bottom, end, offset, side, hasFoot } = corner;
    const [first, last] = [left * columnWidth + offset, right * columnWidth + offset + 8];
    const along = (at, low, high) => (high - at > at - low ? at + CROSS : at - CROSS);
    const upright = side === "start" ? first : last;
    if (Math.abs(x - upright) <= REACH && y >= top && y <= bottom) {
        return { x: upright, y: along(y, top, bottom) };
    }
    if (hasFoot && Math.abs(y - end) <= REACH && x >= first && x <= last) {
        return { x: along(x, first, last), y: end };
    }
    return null;
}
