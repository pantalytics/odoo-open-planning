// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { ProjectTaskCalendarModel } from "@project/views/project_task_calendar/project_task_calendar_model";
import { deserializeDateTime, serializeDateTime } from "@web/core/l10n/dates";
import { patch } from "@web/core/utils/patch";

const START = "pan_planned_start";
const STOP = "date_deadline";

/** A task that is planned lasts from its planned start to its deadline; one that is not is on its deadline. */
patch(ProjectTaskCalendarModel.prototype, {
    get panHasStart() {
        return START in this.meta.activeFields && this.meta.fieldMapping.date_start === STOP;
    },

    computeRangeDomain(data) {
        if (!this.panHasStart) {
            return super.computeRangeDomain(data);
        }
        const [start, stop] = [data.range.start, data.range.end].map((date) => serializeDateTime(date));
        return [[STOP, ">=", start], "|", [STOP, "<=", stop], [START, "<=", stop]];
    },

    normalizeRecord(rawRecord) {
        const record = super.normalizeRecord(rawRecord);
        if (this.panHasStart && rawRecord[START]) {
            const start = deserializeDateTime(rawRecord[START]);
            const end = deserializeDateTime(rawRecord[STOP]);
            if (start < end) {
                Object.assign(record, { start, end, duration: end.diff(start, "hours").hours });
            }
        }
        return record;
    },

    buildRawRecord(partialRecord, options = {}) {
        const values = super.buildRawRecord(partialRecord, options);
        const old = partialRecord.id && this.records[partialRecord.id];
        if (!this.panHasStart || !old?.rawRecord[START]) {
            return values;
        }
        const { start } = partialRecord;
        const end = partialRecord.end?.isValid ? partialRecord.end : start.plus({ hours: old.duration });
        values[STOP] = serializeDateTime(end);
        if (!old.rawRecord.pan_has_orders) {
            values[START] = serializeDateTime(start);
        }
        return values;
    },
});
