// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { Component, useState } from "@odoo/owl";
import { BAR_HEIGHT } from "./pan_gantt_data";

/** What appears around a bar under the mouse. By itself, so that a pointer that moves does not draw the timeline again. */
export class PanGanttTools extends Component {
    static template = "pan_web_gantt.Tools";
    static props = { hover: Object, count: Number, onSplit: Function, onUnlink: Function };

    setup() {
        this.hover = useState(this.props.hover);
    }

    get cutStyle() {
        return this.placeStyle(this.hover.cut);
    }

    get crossStyle() {
        const { x, y } = this.hover.cross;
        return `inset-inline-start: ${x}px; top: ${y}px;`;
    }

    placeStyle({ left, top }) {
        return `inset-inline-start: ${(left / this.props.count) * 100}%; top: ${top}px; --o-pan-gantt-bar: ${BAR_HEIGHT - 3}px;`;
    }
}
