// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { onMounted, onWillUnmount } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { localization } from "@web/core/l10n/localization";
import { BAR_HEIGHT } from "./pan_gantt_data";
import { getExtent, shift, snap, toMoment, toPosition } from "./pan_gantt_scales";

const DISTANCE = 4; // pixels a mouse moves before a click becomes a drag
const TOUCH_DELAY = 350; // milliseconds a finger rests before it drags instead of scrolls
const TOUCH_DISTANCE = 10;
const EDGE = 36; // pixels from the border where the view scrolls along

/**
 * Drag with a mouse, a pen or a finger: a bar to another time or row, one of its ends, or an empty part of a row to
 * make something there. The bar itself stays where it is until the drop; a ghost shows what the drop will do.
 * A drop outside the timeline does nothing, as Escape. From the dot of a bar the drag goes to another bar.
 *
 * @param {Object} params
 * @param {Object} params.scrollerRef the element that scrolls
 * @param {Object} params.bodyRef the element the rows are in
 * @param {() => Object} params.getModel
 * @param {(key: string) => Object} params.getBar
 * @param {(drop: Object) => void} params.onDrop {mode, bar, row, start, stop, isCopy}, {mode: "link", bar, other} or
 * {mode: "select", rows, span}: the first and the last row, and the positions between which was dragged
 */
export function usePanGanttDrag({ scrollerRef, bodyRef, getModel, getBar, onDrop }) {
    let drag = null;
    let timer = null;
    let frame = null;
    let ignoreClick = false;

    /** Where the pointer is: how many columns from the left and which row. */
    const locate = (x, y) => {
        const model = getModel();
        const rect = bodyRef.el.querySelector(".o_pan_gantt_lines").getBoundingClientRect();
        const fromLeft = localization.direction === "rtl" ? rect.right - x : x - rect.left;
        const position = (fromLeft / rect.width) * model.columns.length;
        const top = y - bodyRef.el.getBoundingClientRect().top;
        const row = model.rows.find((other) => top < other.top + other.height) || model.rows.at(-1);
        return { position, row, y: top };
    };

    /** Whether the pointer is over the part of the timeline that is on the screen; to move a bar, over its rows. */
    const isInside = (x, y) => {
        const scroller = scrollerRef.el;
        const box = scroller.getBoundingClientRect();
        const labels = scroller.querySelector(".o_pan_gantt_corner").getBoundingClientRect();
        const foot = scroller.querySelector(".o_pan_gantt_foot");
        const [left, right] = localization.direction === "rtl" ? [box.left, labels.left] : [labels.right, box.right];
        let bottom = foot ? Math.min(box.bottom, foot.getBoundingClientRect().top) : box.bottom;
        if (drag.mode === "move") {
            bottom = Math.min(bottom, bodyRef.el.getBoundingClientRect().bottom);
        }
        return x >= left && x <= right && y >= labels.bottom && y <= bottom;
    };

    /** The times and the row a drop here gives. */
    const target = (x, y) => {
        const model = getModel();
        const { columns, grid } = model;
        const { position, row } = locate(x, y);
        const { mode, bar } = drag;
        const [a, b] = [drag.position, position].sort((one, other) => one - other);
        if (mode === "select") {
            return { rows: [drag.row, row], span: [Math.max(0, a), Math.min(columns.length, b)] };
        }
        if (mode === "create") {
            if (grid === "day") {
                const [first, last] = [Math.floor(a * 4) / 4, Math.ceil(b * 4) / 4];
                return { row: drag.row, start: toMoment(columns, first), stop: toMoment(columns, last) };
            }
            const [start, stop] = model.wholeDays(toMoment(columns, a), toMoment(columns, b));
            return { row: drag.row, start, stop };
        }
        const { record } = bar;
        const step = snap(grid, columns, position - drag.position, mode !== "move");
        if (mode === "move") {
            const canDrop = !row.isGroup && model.canDropOn(bar.row, row);
            const { start } = record;
            const newStart = shift(start, step);
            // By days both ends keep their time on the clock, by hours the length stays.
            return { row: canDrop ? row : bar.row, start: newStart, stop: shift(record.stop, step) };
        }
        if (mode === "start") {
            const start = shift(record.start, step);
            return { row: bar.row, start: start < record.stop ? start : record.start, stop: record.stop };
        }
        const stop = shift(record.stop, step);
        return { row: bar.row, start: record.start, stop: stop > record.start ? stop : record.stop };
    };

    /** A line from the dot to the pointer, and the bar a drop would link. */
    const drawThread = () => {
        const { bar, ghost, x, y, over } = drag;
        const box = ghost.parentElement.getBoundingClientRect();
        const isRtl = localization.direction === "rtl";
        const right = (bar.right / getModel().columns.length) * box.width;
        const fromX = isRtl ? box.width - right : right;
        const fromY = bar.row.top + bar.row.barTop + bar.lane * BAR_HEIGHT + BAR_HEIGHT / 2;
        const [toX, toY] = [x - box.left, y - box.top];
        Object.assign(ghost.style, {
            left: `${fromX}px`,
            top: `${fromY}px`,
            width: `${Math.hypot(toX - fromX, toY - fromY)}px`,
            transform: `rotate(${Math.atan2(toY - fromY, toX - fromX)}rad)`,
        });
        const element = over?.closest?.(".o_pan_gantt_bar");
        const other = element && getBar(element.dataset.key);
        const isTarget = Boolean(other && getModel().canLink(bar.record, other.record));
        if (drag.element !== element) {
            drag.element?.classList.remove("o_pan_gantt_bar_target");
            drag.element = element;
        }
        element?.classList.toggle("o_pan_gantt_bar_target", isTarget);
        drag.target = { other: isTarget ? other : null };
    };

    const draw = () => {
        const model = getModel();
        drag.isInside = isInside(drag.x, drag.y);
        if (drag.mode === "link") {
            return drawThread();
        }
        drag.ghost.classList.toggle("d-none", !drag.isInside);
        const count = model.columns.length;
        const { row, start, stop, rows, span } = (drag.target = target(drag.x, drag.y));
        if (rows) {
            const [first, last] = rows.toSorted((one, other) => one.top - other.top);
            Object.assign(drag.ghost.style, {
                insetInlineStart: `${(span[0] / count) * 100}%`,
                width: `${((span[1] - span[0]) / count) * 100}%`,
                top: `${first.top}px`,
                height: `${last.top + last.height - first.top}px`,
            });
            return;
        }
        let [left, right] = [toPosition(model.columns, start), toPosition(model.columns, stop)];
        if (model.grid !== "day") {
            [left, right] = getExtent(model.grid, model.columns, start, stop);
        }
        Object.assign(drag.ghost.style, {
            insetInlineStart: `${(left / count) * 100}%`,
            width: `${(Math.max(right - left, 0.1) / count) * 100}%`,
            top: `${row.top + 2}px`,
            height: `${(drag.mode === "move" ? row.height : (drag.bar?.row || row).height) - 4}px`,
        });
        drag.ghost.firstElementChild.textContent = model.formatTimes(start, stop);
        drag.ghost.classList.toggle("o_pan_gantt_ghost_copy", drag.mode === "move" && drag.isCopy);
    };

    /** Near a border the view scrolls along, so that a bar can go to a row that is not on the screen. */
    const follow = () => {
        const scroller = scrollerRef.el;
        const rect = scroller.getBoundingClientRect();
        const pull = (at, low, high) => (at < low + EDGE ? at - low - EDGE : at > high - EDGE ? at - high + EDGE : 0);
        const head = scroller.querySelector(".o_pan_gantt_head").offsetHeight;
        const down = pull(drag.y, rect.top + head, rect.bottom);
        const labels = scroller.querySelector(".o_pan_gantt_corner").offsetWidth;
        const isRtl = localization.direction === "rtl";
        const across = pull(drag.x, rect.left + (isRtl ? 0 : labels), rect.right - (isRtl ? labels : 0));
        if (down || across) {
            scroller.scrollBy(across / 3, down / 3);
            draw();
        }
        frame = browser.requestAnimationFrame(follow);
    };

    const activate = () => {
        const model = getModel();
        drag.isActive = true;
        const ghost = document.createElement("div");
        const isLink = drag.mode === "link";
        ghost.className = isLink ? "o_pan_gantt_thread" : "o_pan_gantt_ghost";
        if (!isLink && drag.mode !== "select") {
            ghost.appendChild(document.createElement("span"));
        }
        drag.ghost = ghost;
        bodyRef.el.querySelector(".o_pan_gantt_ghosts:not(.o_pan_gantt_mark_lines)").appendChild(ghost);
        scrollerRef.el.classList.add("o_pan_gantt_dragging");
        if (drag.bar && !isLink) {
            drag.element = scrollerRef.el.querySelector(`[data-key="${CSS.escape(drag.bar.key)}"]`);
            drag.element?.classList.add("o_pan_gantt_bar_dragged");
        }
        model.dragging = true;
        draw();
        follow();
    };

    const stop = () => {
        browser.clearTimeout(timer);
        browser.cancelAnimationFrame(frame);
        drag?.ghost?.remove();
        drag?.element?.classList.remove("o_pan_gantt_bar_dragged", "o_pan_gantt_bar_target");
        scrollerRef.el?.classList.remove("o_pan_gantt_dragging");
        getModel().dragging = false;
        drag = null;
        for (const [name, handler] of Object.entries(whileDown)) {
            window.removeEventListener(name, handler, true);
        }
    };

    const whileDown = {
        pointermove(ev) {
            if (ev.pointerId !== drag.pointerId) {
                return;
            }
            Object.assign(drag, { x: ev.clientX, y: ev.clientY, isCopy: ev.ctrlKey || ev.metaKey, over: ev.target });
            if (drag.isActive) {
                ev.preventDefault();
                return draw();
            }
            const moved = Math.hypot(ev.clientX - drag.fromX, ev.clientY - drag.fromY);
            if (drag.isTouch) {
                if (moved > TOUCH_DISTANCE) {
                    stop(); // a finger that moves at once is scrolling
                }
            } else if (moved > DISTANCE) {
                activate();
            }
        },
        pointerup(ev) {
            if (ev.pointerId !== drag.pointerId) {
                return;
            }
            const { isActive, mode, bar, isCopy } = drag;
            if (isActive) {
                ev.preventDefault();
                Object.assign(drag, { x: ev.clientX, y: ev.clientY, over: ev.target });
                draw();
                const { isInside } = drag;
                const drop = { ...drag.target, mode, bar, isCopy: mode === "move" && isCopy };
                ignoreClick = true;
                browser.setTimeout(() => (ignoreClick = false));
                stop();
                if (isInside) {
                    onDrop(drop);
                }
            } else {
                stop();
            }
        },
        pointercancel: () => stop(),
        blur: (ev) => ev.target === window && stop(),
        keydown(ev) {
            if (ev.key === "Escape" && drag.isActive) {
                ev.preventDefault();
                ev.stopPropagation();
                stop();
                // The button is still down: letting go is not a click.
                ignoreClick = true;
                const release = () => browser.setTimeout(() => (ignoreClick = false));
                window.addEventListener("pointerup", release, { once: true, capture: true });
            }
        },
    };

    const onPointerDown = (ev) => {
        if (drag || ev.button !== 0 || !ev.isPrimary) {
            return;
        }
        const model = getModel();
        const dot = ev.target.closest(".o_pan_gantt_dot");
        const element = ev.target.closest(".o_pan_gantt_bar");
        let mode = "create";
        let bar = null;
        if (dot) {
            mode = "link";
            bar = getBar(dot.dataset.key);
        } else if (element) {
            bar = getBar(element.dataset.key);
            if (!bar || !model.canMove(bar.record)) {
                return;
            }
            const handle = ev.target.closest(".o_pan_gantt_handle");
            mode = handle ? handle.dataset.side : "move";
        } else if (!ev.target.closest(".o_pan_gantt_cells")) {
            return;
        } else if (model.canSelect && ev.pointerType !== "touch" && (ev.ctrlKey || ev.metaKey || ev.shiftKey)) {
            mode = "select";
        } else if (!model.canFill) {
            return;
        }
        const { position, row } = locate(ev.clientX, ev.clientY);
        const isTouch = ev.pointerType === "touch";
        drag = { mode, bar, row, position, isTouch, pointerId: ev.pointerId };
        Object.assign(drag, { x: ev.clientX, y: ev.clientY, fromX: ev.clientX, fromY: ev.clientY });
        for (const [name, handler] of Object.entries(whileDown)) {
            window.addEventListener(name, handler, true);
        }
        if (isTouch) {
            timer = browser.setTimeout(activate, TOUCH_DELAY);
        }
    };

    // A finger that drags must not scroll the page. Only a listener that is not passive can say so.
    const onTouchMove = (ev) => drag?.isActive && ev.cancelable && ev.preventDefault();
    const onContextMenu = (ev) => drag?.isTouch && ev.preventDefault();
    onMounted(() => {
        const { el } = scrollerRef;
        el.addEventListener("pointerdown", onPointerDown);
        el.addEventListener("touchmove", onTouchMove, { passive: false });
        el.addEventListener("contextmenu", onContextMenu);
    });
    onWillUnmount(stop);

    return {
        locate,
        /** True for the click the browser still sends after a drop. */
        get isDropClick() {
            return ignoreClick;
        },
    };
}
