// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { Component, onMounted, onPatched, onWillUnmount, onWillUpdateProps, reactive, useEffect, useRef, useState } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { localization } from "@web/core/l10n/localization";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { useBus } from "@web/core/utils/hooks";
import { uniqueId } from "@web/core/utils/functions";
import { formatFloat } from "@web/core/utils/numbers";
import { formatFloatTime } from "@web/views/fields/formatters";
import { usePanGanttDrag } from "./pan_gantt_drag";
import { BAR_HEIGHT } from "./pan_gantt_data";
import { getCorner, getCross } from "./pan_gantt_links";
import { PanGanttPopover } from "./pan_gantt_popover";
import { usePrinting } from "./pan_gantt_print";
import { HOUR, SCALES, shift, toMoment, toPosition } from "./pan_gantt_scales";
import { PanGanttTools } from "./pan_gantt_tools";

const { DateTime } = luxon;

const SPARE = 400; // pixels of rows drawn above and below the screen
const DOT = 16; // pixels the dot after a bar takes
const TOOLS_DELAY = 250; // milliseconds the tools of a bar stay when the pointer leaves it
const KEY_DELAY = 700; // milliseconds without a key before a move by keyboard is saved

export class PanGanttRenderer extends Component {
    static template = "pan_web_gantt.Renderer";
    static components = { PanGanttTools };
    static props = {
        model: Object,
        onOpen: Function,
        onCreate: Function,
        onChange: Function,
        onCopy: Function,
        onDelete: Function,
        onDeleteSelected: Function,
        onSplit: Function,
        onLink: Function,
        onUnlink: Function,
    };

    setup() {
        this.scrollerRef = useRef("scroller");
        this.bodyRef = useRef("body");
        this.state = useState({ from: 0, to: 1500, focus: null, isPrinting: false, spoken: "" });
        this.id = uniqueId("pan_gantt_");
        usePrinting(this.state);
        this.popover = usePopover(PanGanttPopover, {
            position: "bottom",
            useBottomSheet: this.env.isSmall,
        });
        this.drag = usePanGanttDrag({
            scrollerRef: this.scrollerRef,
            bodyRef: this.bodyRef,
            getModel: () => this.model,
            getBar: (key) => this.findBar(key),
            onDrop: (drop) => this.onDrop(drop),
        });
        this.hover = reactive({ cut: null, dot: null, cross: null });
        this.nudged = null;
        this.wantsFocus = false;
        this.measure = this.measure.bind(this);
        const observer = new ResizeObserver(this.measure);
        onMounted(() => observer.observe(this.scrollerRef.el));
        onWillUnmount(() => {
            observer.disconnect();
            this.hideTools();
            this.saveNudge();
        });
        this.shownRows = this.model.rows;
        onWillUpdateProps(() => {
            // Other rows after a load or a change; the same ones when only the selection changed.
            if (this.shownRows !== this.model.rows) {
                this.shownRows = this.model.rows;
                this.hideTools();
                !this.nudged && this.popover.close();
            }
        });
        const focus = () => {
            if (this.wantsFocus) {
                this.wantsFocus = false;
                this.elementOf(this.state.focus)?.focus({ preventScroll: true });
            }
        };
        onPatched(focus);
        useBus(this.model.bus, "select", () => this.render());
        // When not everything fits a day opens at the time work starts, a month or week at today or its first day.
        useEffect(
            () => this.scrollToStart(),
            () => [this.model.scale, this.model.period.start.toMillis()]
        );
    }

    get model() {
        return this.props.model;
    }

    // --------------------------------------------------------------------------------------------- drawing

    get gridStyle() {
        const { columns, grid } = this.model;
        return `--o-pan-gantt-columns: ${columns.length}; --o-pan-gantt-column: ${SCALES[grid].minWidth}px;`;
    }

    get gridLabel() {
        return this.env.config?.getDisplayName?.() || undefined;
    }

    /** What the rows are, for a screen reader. */
    get rowsLabel() {
        const { groupBy, meta } = this.model;
        return groupBy.map((name) => meta.fields[name.split(":")[0]]?.string).join(", ") || undefined;
    }

    /** A column with its whole date, for a screen reader: on the screen the title above has the month. */
    columnLabel({ date, start }) {
        const { grid } = this.model;
        if (grid === "day") {
            return this.model.formatTime(start);
        }
        return date.toLocaleString(
            grid === "year"
                ? { month: "long", year: "numeric" }
                : { weekday: grid === "quarter" ? undefined : "long", day: "numeric", month: "long" }
        );
    }

    /** Only the rows on the screen, and some around it. On paper all of them. */
    get visibleRows() {
        const { from, to, isPrinting } = this.state;
        if (isPrinting) {
            return this.model.rows;
        }
        return this.model.rows.filter((row) => row.top + row.height > from && row.top < to);
    }

    /** The lines of which a part is on the screen. */
    get visibleLinks() {
        const { from, to } = this.state;
        return this.model.links
            .map((link) => ({ key: link.key, ...getCorner(link) }))
            .filter(({ top, bottom }) => bottom >= from && top <= to)
            .map(({ key, classes, left, right, top, bottom, offset }) => ({
                key,
                classes: classes.join(" "),
                style:
                    `inset-inline-start: calc(${this.percent(left)} + ${offset}px); ` +
                    `width: calc(${this.percent(right - left)} + 8px); ` +
                    `top: ${top}px; height: ${Math.max(0, bottom - top)}px;`,
            }));
    }

    markStyle({ position, room }) {
        const end = this.percent(this.model.columns.length - position);
        return `inset-inline-end: ${end}; max-width: min(12rem, ${this.percent(room)});`;
    }

    measure() {
        const { el } = this.scrollerRef;
        if (!el) {
            return;
        }
        // In steps, so that not every pixel scrolled draws again.
        const from = Math.max(0, Math.floor((el.scrollTop - SPARE) / 200) * 200);
        const to = Math.ceil((el.scrollTop + el.clientHeight + SPARE) / 200) * 200;
        if (from !== this.state.from || to !== this.state.to) {
            Object.assign(this.state, { from, to });
        }
    }

    scrollToStart() {
        const { columns, grid, meta } = this.model;
        const { el } = this.scrollerRef;
        const width = el.querySelector(".o_pan_gantt_lines").offsetWidth / columns.length;
        const now = Date.now();
        const index =
            grid === "day"
                ? Math.floor(Math.max(0, meta.dayStart - 1))
                : columns.findIndex((column) => column.start <= now && now < column.stop);
        if (el.scrollWidth > el.clientWidth) {
            el.scrollTo({ left: (localization.direction === "rtl" ? -1 : 1) * Math.max(index, 0) * width });
        }
    }

    percent(columns) {
        return `${(columns / this.model.columns.length) * 100}%`;
    }

    spanStyle({ left, right }) {
        return `inset-inline-start: ${this.percent(left)}; width: ${this.percent(right - left)};`;
    }

    /** Where a bar starts below the top of all rows. */
    barTop(bar) {
        return bar.row.top + bar.row.barTop + bar.lane * BAR_HEIGHT;
    }

    barStyle(bar) {
        const top = bar.row.barTop + bar.lane * BAR_HEIGHT;
        return `${this.spanStyle(bar)} top: ${top}px; height: ${BAR_HEIGHT - 3}px;`;
    }

    /** What a bar looks like. Worked out when it is first drawn, as most of a month is never on the screen. */
    look(bar) {
        if (!bar.look) {
            const { model } = this;
            const { record, row } = bar;
            const label = model.getLabel(record, row);
            const times = model.formatTimes(record.start, record.stop);
            const { dateStart, fields, showTime } = model.meta;
            let shown = showTime && ["day", "week"].includes(model.grid) ? times : "";
            if (showTime && model.grid === "month" && fields[dateStart].type === "datetime") {
                // A day of a month has room for the start.
                shown = model.formatTime(record.start);
            }
            const isDashed = model.is(model.meta.dashed, record);
            const isWarning = model.is(model.meta.warning, record);
            const isDanger = model.is(model.meta.danger, record);
            const classes = [`o_pan_gantt_color_${model.getColor(record)}`];
            const add = (name, on) => on && classes.push(name);
            add("o_pan_gantt_bar_dashed", isDashed);
            add("o_pan_gantt_bar_warning", isWarning);
            add("o_pan_gantt_bar_danger", isDanger);
            add("o_pan_gantt_bar_cut_left", bar.isCutLeft);
            add("o_pan_gantt_bar_cut_right", bar.isCutRight);
            bar.look = {
                label,
                times: shown || (label ? "" : times),
                aria: [times, label, row.label, (isWarning || isDanger) && _t("Warning")].filter(Boolean).join(", "),
                classes: classes.join(" "),
                isWarning,
                canMove: model.canMove(record),
                canResize: model.canResize(record),
                progress: model.meta.progress ? Math.max(0, Math.min(100, record.raw[model.meta.progress] || 0)) : null,
            };
        }
        return bar.look;
    }

    /** What changes without a new look: whether a bar is in the light, or selected. */
    barState({ record }) {
        const { highlight, selection } = this.model;
        return {
            o_pan_gantt_bar_highlight: highlight.has(record.id),
            o_pan_gantt_bar_selected: selection.ids.has(record.id),
        };
    }

    /** For a screen reader, while there is a selection. */
    barPressed({ record }) {
        const { ids } = this.model.selection;
        return ids.size ? String(ids.has(record.id)) : undefined;
    }

    selectedCells(row) {
        const { cells } = this.model.selection;
        return cells.size ? [...cells.values()].filter((cell) => cell.row.key === row.key) : [];
    }

    /** Hours as 40 or 37:30; anything else as a number. */
    formatAmount(value) {
        const { capacity, fields } = this.model.meta;
        const isTime = fields[capacity].type === "float" && /hours|time/.test(capacity);
        const minutes = Math.round(value * 60) % 60;
        return isTime && minutes
            ? formatFloatTime(value, { noLeadingZeroHour: true })
            : formatFloat(value, { digits: [16, 0] });
    }

    /** Below a column there is room for whole numbers only. */
    formatTotal(value) {
        return value ? formatFloat(value, { digits: [16, 0] }) : "";
    }

    get tabKey() {
        const { focus } = this.state;
        if (focus && (this.findBar(focus) || this.findRow(focus))) {
            return focus;
        }
        const row = this.model.rows[0];
        return row ? row.bars?.[0]?.key || row.key : null;
    }

    findRow(key) {
        return this.model.rows.find((row) => row.key === key);
    }

    findBar(key) {
        for (const row of this.model.rows) {
            const bar = row.bars?.find((other) => other.key === key);
            if (bar) {
                return bar;
            }
        }
        return null;
    }

    elementOf(key) {
        return key && this.scrollerRef.el?.querySelector(`[data-key="${CSS.escape(key)}"]`);
    }

    // ---------------------------------------------------------------------------------------------- pointer

    onDrop({ mode, bar, row, start, stop, isCopy, other, rows, span }) {
        if (mode === "select") {
            return this.model.selectArea(rows, span);
        }
        if (mode === "link") {
            if (other) {
                this.props.onLink(bar.record, other.record);
            }
        } else if (mode === "create") {
            this.props.onCreate(row, start, stop);
        } else if (isCopy && this.model.meta.canCreate) {
            this.props.onCopy(bar.record, { start, stop, from: bar.row, to: row });
        } else {
            this.props.onChange(bar.record, { start, stop, from: bar.row, to: row });
        }
    }

    onClick(ev) {
        if (this.drag.isDropClick) {
            return;
        }
        if (this.model.highlight.size) {
            this.model.highlight.clear();
            this.render();
        }
        const element = ev.target.closest(".o_pan_gantt_bar");
        const { selection } = this.model;
        const isSelecting = this.model.canSelect && (ev.ctrlKey || ev.metaKey || ev.shiftKey);
        const hadSelection = !isSelecting && Boolean(selection.ids.size || selection.cells.size);
        if (hadSelection) {
            this.model.select();
        }
        if (element) {
            const bar = this.findBar(element.dataset.key);
            return isSelecting ? this.model.toggleRecord(bar.record) : this.showDetails(bar, element);
        }
        const label = ev.target.closest(".o_pan_gantt_label_group");
        if (label) {
            return this.model.toggleRow(this.findRow(label.dataset.key));
        }
        if (!ev.target.closest(".o_pan_gantt_cells")) {
            return;
        }
        const { position, row } = this.drag.locate(ev.clientX, ev.clientY);
        if (isSelecting) {
            this.model.toggleCell(row, Math.floor(position));
        } else if (this.model.canFill && !hadSelection) {
            this.createAt(row, position);
        }
    }

    // ------------------------------------------------------------------------------------------------ tools

    /** With a mouse: what can be done with the bar or the line under the pointer. */
    onPointerMove(ev) {
        if (ev.pointerType === "touch" || this.model.dragging) {
            return this.hideTools();
        }
        if (ev.target.closest(".o_pan_gantt_tools")) {
            return browser.clearTimeout(this.toolsTimer);
        }
        const element = ev.target.closest(".o_pan_gantt_bar");
        const cross = element ? null : this.getCross(ev);
        if (!element && !cross) {
            return this.leaveTools();
        }
        browser.clearTimeout(this.toolsTimer);
        const { key } = element?.dataset || {};
        if (this.hovered?.key !== key) {
            this.hovered = key ? this.findBar(key) : null;
        }
        const { hovered } = this;
        this.hover.cross = cross;
        this.hover.cut = hovered && this.getCut(hovered, this.drag.locate(ev.clientX, ev.clientY).position);
        this.hover.dot = hovered && this.getDot(hovered);
    }

    /** The cross that takes away the line under the mouse. It stays where it is while the mouse goes to it. */
    getCross(ev) {
        const { model } = this;
        if (!model.meta.editDepends || !model.links.length || !ev.target.closest(".o_pan_gantt_cells")) {
            return null;
        }
        const { position, y } = this.drag.locate(ev.clientX, ev.clientY);
        const width = this.bodyRef.el.querySelector(".o_pan_gantt_lines").offsetWidth / model.columns.length;
        for (const link of model.links) {
            const at = getCross(getCorner(link), width, { x: position * width, y });
            if (at && model.canUnlink(link)) {
                return this.hover.cross?.key === link.key ? this.hover.cross : { key: link.key, link, ...at };
            }
        }
        return null;
    }

    /** The dot after the end of a bar, to drag to the bar that has to wait for it. */
    getDot(bar) {
        const { editDepends, canEdit } = this.model.meta;
        if (!editDepends || !canEdit) {
            return null;
        }
        // Where there is no room after it, the dot is on the bar itself: at the edge, or with a bar right after it.
        const { columns } = this.model;
        const room = (DOT / this.bodyRef.el.querySelector(".o_pan_gantt_lines").offsetWidth) * columns.length;
        const isTight =
            bar.right + room > columns.length ||
            bar.row.bars.some((other) => other.lane === bar.lane && other.left >= bar.right && other.left < bar.right + room);
        return { key: bar.key, left: bar.right, top: this.barTop(bar), isTight };
    }

    getCut(bar, position) {
        const { model } = this;
        const { columns, grid } = model;
        if (!model.canSplit(bar.record)) {
            return null;
        }
        const at = model.cutAt(bar.record, toMoment(columns, position), grid !== "day");
        const left = at === null ? 0 : toPosition(columns, at);
        // A night drawn on one day has its change of day at the end of the bar: nothing to aim at.
        if (left <= bar.left || left >= bar.right) {
            return null;
        }
        const date = DateTime.fromMillis(at);
        const day = date.toLocaleString({ weekday: "short", day: "numeric", month: "short" });
        return { at, left, top: this.barTop(bar), title: _t("Split: %s", grid === "day" ? model.formatTime(at) : day) };
    }

    onCut() {
        const { at } = this.hover.cut;
        const { record } = this.hovered;
        this.hideTools();
        this.props.onSplit(record, at);
    }

    /** From a bar to one of its tools is a small way that is not on either. */
    leaveTools() {
        browser.clearTimeout(this.toolsTimer);
        this.toolsTimer = browser.setTimeout(() => this.hideTools(), TOOLS_DELAY);
    }

    onUnlink() {
        const { from, to } = this.hover.cross.link;
        this.hideTools();
        this.props.onUnlink(from.record, to.record);
    }

    hideTools() {
        browser.clearTimeout(this.toolsTimer);
        this.hovered = null;
        Object.assign(this.hover, { cut: null, dot: null, cross: null });
    }

    createAt(row, position) {
        const { model } = this;
        const moment = toMoment(model.columns, position);
        if (model.grid === "day") {
            const start = model.columns[Math.min(model.columns.length - 1, Math.floor(position))].start;
            this.props.onCreate(row, start, start + HOUR);
        } else {
            this.props.onCreate(row, ...model.wholeDays(moment, moment));
        }
    }

    onDblClick(ev) {
        const element = ev.target.closest(".o_pan_gantt_bar");
        if (element) {
            this.popover.close();
            this.props.onOpen(this.findBar(element.dataset.key).record);
        }
    }

    showDetails(bar, element) {
        const { model } = this;
        const { record } = bar;
        this.state.focus = bar.key;
        const lines = model.meta.popoverFields
            .map(({ name, string }) => ({ name, string, value: this.formatField(name, record.raw[name]) }))
            .filter(({ value }) => value);
        const act = (action) => () => {
            this.popover.close();
            action(record);
        };
        this.popover.open(element, {
            title: model.getLabel(record, { path: [] }),
            times: model.formatTimes(record.start, record.stop),
            // Longer than a day the times say the days too.
            date:
                record.stop - record.start < 24 * HOUR
                    ? DateTime.fromMillis(record.start).toLocaleString({ weekday: "long", day: "numeric", month: "long" })
                    : "",
            lines,
            onOpen: act(this.props.onOpen),
            onSplit: model.canSplit(record) ? act((one) => this.props.onSplit(one)) : null,
            onDelete: model.canRemove(record) ? act(this.props.onDelete) : null,
            openLabel: model.canMove(record) ? _t("Edit") : _t("View"),
        });
    }

    formatField(name, value) {
        const { type } = this.model.meta.fields[name];
        if (type === "float") {
            return value ? (/hours|time/.test(name) ? formatFloatTime(value) : formatFloat(value)) : "";
        }
        if (type === "boolean") {
            return value ? _t("Yes") : "";
        }
        return this.model.formatValue(name, value);
    }

    // --------------------------------------------------------------------------------------------- keyboard

    onFocusIn(ev) {
        const { key } = ev.target.dataset;
        if (key && key !== this.state.focus) {
            this.state.focus = key;
        }
    }

    focusOn(key) {
        const row = this.findRow(key) || this.findBar(key)?.row;
        if (!row) {
            return;
        }
        this.state.focus = key;
        const { el } = this.scrollerRef;
        const head = el.querySelector(".o_pan_gantt_head").offsetHeight;
        const foot = el.querySelector(".o_pan_gantt_foot")?.offsetHeight || 0;
        const room = el.clientHeight - head - foot;
        if (row.top < el.scrollTop) {
            el.scrollTop = row.top;
        } else if (row.top + row.height > el.scrollTop + room) {
            el.scrollTop = row.top + row.height - room;
        }
        this.measure();
        const element = this.elementOf(key);
        if (element) {
            element.focus({ preventScroll: true });
            element.scrollIntoView?.({ block: "nearest", inline: "nearest" });
        } else {
            this.wantsFocus = true;
        }
    }

    onKeydown(ev) {
        const key = ev.target.dataset?.key;
        const bar = key && this.findBar(key);
        const row = bar ? bar.row : key && this.findRow(key);
        if (!row) {
            return;
        }
        const isRtl = localization.direction === "rtl";
        const across = { ArrowLeft: isRtl ? 1 : -1, ArrowRight: isRtl ? -1 : 1 }[ev.key];
        const down = { ArrowUp: -1, ArrowDown: 1 }[ev.key];
        const change = ev.ctrlKey || ev.metaKey || ev.altKey;
        let done = true;
        if (bar && ev.ctrlKey && ev.key === " " && this.model.canSelect) {
            this.model.toggleRecord(bar.record);
        } else if (bar && change && !ev.shiftKey && (across || down)) {
            this.nudge(bar, across, down);
        } else if (bar && ev.shiftKey && !change && across) {
            this.nudge(bar, across, 0, true);
        } else if (change || ev.shiftKey) {
            done = false;
        } else if (across) {
            const next = bar ? row.bars[row.bars.indexOf(bar) + across] : across > 0 && row.bars?.[0];
            this.focusOn(next ? next.key : across < 0 ? row.key : key);
        } else if (down) {
            this.focusRow(row, down, bar);
        } else if (ev.key === "Enter" || ev.key === " ") {
            if (bar) {
                this.saveNudge();
                this.props.onOpen(bar.record);
            } else if (row.isGroup) {
                this.model.toggleRow(row);
                this.wantsFocus = true;
            } else if (this.model.canFill) {
                const today = this.model.columns.findIndex((column) => column.isToday);
                this.createAt(row, this.model.grid === "day" ? this.model.meta.dayStart : Math.max(0, today));
            }
        } else if (ev.key === "Delete" && bar && this.model.selection.ids.has(bar.record.id)) {
            this.props.onDeleteSelected();
        } else if (ev.key === "Delete" && bar && this.model.canRemove(bar.record)) {
            this.props.onDelete(bar.record);
        } else if (ev.key.toLowerCase() === "s" && bar && this.model.canSplit(bar.record)) {
            this.props.onSplit(bar.record);
        } else {
            done = false;
        }
        if (done) {
            ev.preventDefault();
            ev.stopPropagation();
        }
    }

    /** To the row above or below: the bar nearest in time, or the row itself when it is empty. */
    focusRow(row, step, bar) {
        const next = this.model.rows[row.index + step];
        if (!next) {
            return;
        }
        const at = bar ? bar.left : 0;
        const nearest = (next.bars || []).reduce(
            (best, other) => (!best || Math.abs(other.left - at) < Math.abs(best.left - at) ? other : best),
            null
        );
        this.focusOn(bar && nearest ? nearest.key : next.key);
    }

    /** A move or resize by keyboard shows at once, and is saved when the keys rest. */
    nudge(bar, across, down, isResize = false) {
        const { model } = this;
        if (!(isResize ? model.canResize(bar.record) : model.canMove(bar.record))) {
            return;
        }
        const { record } = bar;
        if (this.nudged && this.nudged.original.id !== record.id) {
            this.saveNudge();
        }
        const from = this.nudged?.from || bar.row;
        let to = bar.row;
        if (down) {
            to = null;
            for (let i = bar.row.index + down; model.rows[i]; i += down) {
                if (!model.rows[i].isGroup && model.canDropOn(from, model.rows[i])) {
                    to = model.rows[i];
                    break;
                }
            }
            to = to || bar.row;
        }
        const days = { days: across || 0 };
        const step = model.grid === "day" ? { ms: (across || 0) * (HOUR / 4) } : days;
        const resizeStep = model.grid === "week" ? { ms: across * HOUR } : step;
        const start = isResize ? record.start : shift(record.start, step);
        const stop = shift(record.stop, isResize ? resizeStep : step);
        if (stop <= start) {
            return;
        }
        this.nudged = { original: this.nudged?.original || record, from, to, start, stop };
        const values = model.changes(record, { start, stop, from: bar.row, to });
        model.preview(record, values);
        this.state.focus = `${to.key}/${record.id}`;
        // The bar keeps the focus, so a screen reader would not say where it went.
        this.state.spoken = `${model.formatTimes(start, stop)}, ${to.label}`;
        this.wantsFocus = true;
        browser.clearTimeout(this.nudgeTimer);
        this.nudgeTimer = browser.setTimeout(() => this.saveNudge(), KEY_DELAY);
    }

    saveNudge() {
        browser.clearTimeout(this.nudgeTimer);
        if (this.nudged) {
            const { original, ...change } = this.nudged;
            this.nudged = null;
            this.wantsFocus = this.scrollerRef.el?.contains(document.activeElement);
            this.props.onChange(original, change);
        }
    }
}
