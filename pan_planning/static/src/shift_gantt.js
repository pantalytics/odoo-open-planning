// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { serializeDate } from "@web/core/l10n/dates";
import { registry } from "@web/core/registry";
import { PanGanttController } from "@pan_web_gantt/pan_gantt_controller";
import { PanGanttModel } from "@pan_web_gantt/pan_gantt_model";
import { PanGanttSelection } from "@pan_web_gantt/pan_gantt_selection";
import { panGanttView } from "@pan_web_gantt/pan_gantt_view";

/** Chosen days get a shift at the times of a template, or at the hours of the person of that row: the server knows both. */
export class ShiftGanttModel extends PanGanttModel {
    async createSelected({ record }) {
        const values = await record.getChanges();
        const rows = new Map();
        for (const { row, index } of this.selection.cells.values()) {
            rows.has(row.key) || rows.set(row.key, [this.rowValues(row), []]);
            rows.get(row.key)[1].push(serializeDate(this.columns[index].date));
        }
        const args = [values, [...rows.values()]];
        try {
            await this.saving.exec(() =>
                this.orm.call(this.meta.resModel, "action_fill_rows", args, { context: this.meta.context })
            );
        } finally {
            await this.load();
        }
    }
}

export class ShiftGanttSelection extends PanGanttSelection {
    /** What the rows say is not asked in the form. */
    getMultiCreatePopoverProps() {
        const props = super.getMultiCreatePopoverProps();
        const { context } = this.props.reactive;
        return { ...props, multiCreateRecordProps: { ...props.multiCreateRecordProps, context } };
    }
}

export class ShiftGanttController extends PanGanttController {
    static components = { ...PanGanttController.components, PanGanttSelection: ShiftGanttSelection };

    setup() {
        super.setup();
        this.selection.showMultiCreateTimeRange = false;
    }

    onSelect() {
        const [cell] = this.model.selection.cells.values();
        const names = cell ? Object.keys(this.model.rowValues(cell.row)) : [];
        this.selection.context = { ...this.props.context, pan_gantt_rows: names };
        return super.onSelect();
    }
}

registry.category("views").add("pan_planning_shift_gantt", {
    ...panGanttView,
    Controller: ShiftGanttController,
    Model: ShiftGanttModel,
});
