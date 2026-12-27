// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { Time } from "@web/core/l10n/time";
import { _t } from "@web/core/l10n/translation";
import { MultiCreatePopover } from "@web/views/view_components/multi_create_popover";
import { MultiSelectionButtons } from "@web/views/view_components/multi_selection_buttons";

/** One form for all cells, as the calendar has it. Here it may also be a night: that ends a day later. */
export class PanGanttMultiCreatePopover extends MultiCreatePopover {
    async isValidMultiCreateData() {
        const { record, timeRange } = this.multiCreateData;
        if (!(await record.checkValidity({ displayNotification: true }))) {
            return false;
        }
        if (timeRange && !(timeRange.start && timeRange.end)) {
            this.notification.add(_t("Invalid time range"), { type: "warning" });
            return false;
        }
        return true;
    }
}

/** What can be done with the bars and cells that are selected: the bar of the calendar, with buttons of the view. */
export class PanGanttSelection extends MultiSelectionButtons {
    static template = "pan_web_gantt.Selection";
    static components = { ...MultiSelectionButtons.components, Popover: PanGanttMultiCreatePopover };
    static props = {
        ...MultiSelectionButtons.props,
        count: Number,
        newCount: Number, // days selected: how many New makes
        canDelete: Boolean,
        times: Array, // hours a day starts and stops at, until somebody chose others
        buttons: Array,
        onButton: Function,
    };

    async loadMultiCreateView() {
        if (this.props.reactive.multiCreateView) {
            await super.loadMultiCreateView();
        }
    }

    getTimeRange() {
        const time = (key, hours) =>
            new Time(this.getItemFromStorage(key, { hour: Math.floor(hours), minute: Math.round((hours % 1) * 60) }));
        const [start, end] = this.props.times;
        return { start: time("timeRange_start", start), end: time("timeRange_end", end) };
    }
}
