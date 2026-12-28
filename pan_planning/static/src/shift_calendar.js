// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { serializeDate } from "@web/core/l10n/dates";
import { registry } from "@web/core/registry";
import { CalendarModel } from "@web/views/calendar/calendar_model";
import { calendarView } from "@web/views/calendar/calendar_view";

/** Several days chosen at once get a shift at the times of a template, or at the hours of the person: the server knows both. */
export class ShiftCalendarModel extends CalendarModel {
    get showMultiCreateTimeRange() {
        return false;
    }

    async multiCreateRecords({ record }, dates) {
        const values = await record.getChanges();
        const { context, resModel } = this.meta;
        const args = [values, dates.map((date) => serializeDate(date))];
        const ids = await this.orm.call(resModel, "action_create_days", args, { context });
        await this.load();
        return ids;
    }
}

registry.category("views").add("pan_planning_shift_calendar", { ...calendarView, Model: ShiftCalendarModel });
