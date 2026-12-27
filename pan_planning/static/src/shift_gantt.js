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
        const { context } = this.props.reactive;
        // Such as the line of an order: not for the next one.
        this.isOfRow = context.pan_gantt_of_row;
        if (this.isOfRow) {
            this.multiCreateValues = undefined;
        }
        const props = super.getMultiCreatePopoverProps();
        return { ...props, multiCreateRecordProps: { ...props.multiCreateRecordProps, context } };
    }

    computeValues(record) {
        return this.isOfRow ? undefined : super.computeValues(record);
    }
}

export class ShiftGanttController extends PanGanttController {
    static components = { ...PanGanttController.components, PanGanttSelection: ShiftGanttSelection };

    setup() {
        super.setup();
        this.selection.showMultiCreateTimeRange = false;
    }

    onSelect() {
        const [first = {}, ...others] = [...this.model.selection.cells.values()].map(({ row }) => this.model.rowValues(row));
        // What cannot be written, such as an order, is for the form to fill in: when it is the same in every row.
        const ofRow = Object.entries(first).filter(
            ([name, value]) => value && this.model.meta.fields[name].readonly && others.every((row) => row[name] === value)
        );
        this.selection.context = {
            ...this.props.context,
            ...Object.fromEntries(ofRow.map(([name, value]) => [`default_${name}`, value])),
            pan_gantt_rows: Object.keys(first),
            pan_gantt_of_row: ofRow.length > 0,
        };
        return super.onSelect();
    }
}

registry.category("views").add("pan_planning_shift_gantt", {
    ...panGanttView,
    Controller: ShiftGanttController,
    Model: ShiftGanttModel,
});
