// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { Component } from "@odoo/owl";

export class PanGanttPopover extends Component {
    static template = "pan_web_gantt.Popover";
    static props = {
        close: { type: Function, optional: true }, // a bottom sheet, on a phone, does not give it
        title: String,
        date: String,
        times: String,
        lines: Array,
        openLabel: String,
        onOpen: Function,
        onSplit: { type: [Function, { value: null }], optional: true },
        onDelete: { type: [Function, { value: null }], optional: true },
    };
}
