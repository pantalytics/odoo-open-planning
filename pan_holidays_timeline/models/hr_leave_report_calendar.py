# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict

import pytz

from odoo import api, fields, models
from odoo.addons.pan_web_gantt_resource.models.resource_resource import LONGEST

OFFICER = "hr_holidays.group_hr_holidays_user"


class HrLeaveReportCalendar(models.Model):
    """The records of Time Off > Overview: who may see whom, and why somebody is away, is up to Odoo."""

    _inherit = "hr.leave.report.calendar"

    pan_reason = fields.Char("Reason", compute="_compute_pan_reason")

    @api.depends("holiday_status_id")
    @api.depends_context("uid", "lang")
    def _compute_pan_reason(self):
        is_officer = self.env.user.has_group(OFFICER)
        for leave in self:
            leave.pan_reason = (
                leave.holiday_status_id.name if is_officer else self.env._("Time Off")
            )

    @api.model
    def _pan_gantt_row_info(self, field_name, values, start, stop):
        info = super()._pan_gantt_row_info(field_name, values, start, stop)
        if field_name != "employee_id":
            return info
        employees = values.sudo()
        closed = {}
        if stop - start <= LONGEST:
            resources = employees.resource_id
            work, __ = resources._pan_get_work(start, stop)
            # Their own time off is on the bars.
            leaves = defaultdict(
                list, resources._pan_get_leaves(start, stop, own=False)
            )
            tz = pytz.timezone(self.env.user.tz or "UTC")
            closed = resources._pan_get_closed(start, stop, tz, work, leaves)
        for employee in employees:
            info[employee.id] = {
                **info.get(employee.id, {}),
                "image": f"/web/image/hr.employee.public/{employee.id}/avatar_128",
                "unavailable": closed.get(employee.resource_id.id, []),
            }
        return info
