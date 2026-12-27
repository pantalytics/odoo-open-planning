# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict
from datetime import timedelta

from odoo import api, fields, models
from odoo.addons.pan_planning.tools import to_local

APPROVER = "hr_timesheet.group_hr_timesheet_approver"


class PlanningShift(models.Model):
    """How far a shift is that has started: the timesheets of that person, on its project or task and on its days, next
    to its hours."""

    _inherit = "pan.planning.shift"

    pan_worked_hours = fields.Float(
        "Worked Hours", compute="_compute_pan_worked", groups=APPROVER
    )
    # Not by group: the view of every planner reads it. It is 0 for who may not read timesheets.
    pan_progress = fields.Float("Progress", compute="_compute_pan_worked")

    @api.depends_context("uid", "allowed_company_ids")
    @api.depends(
        "allocated_hours", "employee_id", "project_id", "start", "stop", "task_id"
    )
    def _compute_pan_worked(self):
        self.pan_worked_hours = self.pan_progress = 0.0
        if not self.env.user.has_group(APPROVER):
            return
        started = self.filtered(
            lambda shift: (
                shift.project_id
                and shift.employee_id
                and shift.start
                and shift.stop
                and shift.start <= fields.Datetime.now()
            )
        )
        if not started:
            return
        worked = started._get_worked_hours()
        for shift in started:
            done = worked.get(shift._origin.id, 0.0)
            shift.pan_worked_hours = done
            if shift.allocated_hours:
                shift.pan_progress = done / shift.allocated_hours * 100

    def _get_worked_hours(self):
        """``{shift id: hours}``. An hour that was worked counts for one shift: one on its task before one on the
        project, the earlier before the later, and what is more than was planned for the last."""
        margin = timedelta(days=1)
        shifts = self.sudo().search(
            [
                ("employee_id", "in", self.employee_id.ids),
                ("project_id", "in", self.project_id.ids),
                ("start", "<", max(self.mapped("stop")) + margin),
                ("stop", ">", min(self.mapped("start")) - margin),
                ("start", "<=", fields.Datetime.now()),
            ]
        )
        days = {}
        for shift in shifts:
            tz = shift._get_tz()
            first = to_local(shift.start, tz).date()
            last = to_local(shift.stop - timedelta(seconds=1), tz).date()
            days[shift] = [
                first + timedelta(days=n) for n in range((last - first).days + 1)
            ]
        result = dict.fromkeys(self._origin.ids, 0.0)
        if not days:
            return result
        # With the rights of the reader.
        rows = self.env["account.analytic.line"]._read_group(
            [
                ("employee_id", "in", shifts.employee_id.ids),
                ("project_id", "in", shifts.project_id.ids),
                ("date", ">=", min(each[0] for each in days.values())),
                ("date", "<=", max(each[-1] for each in days.values())),
            ],
            ["employee_id", "project_id", "task_id", "date:day"],
            ["unit_amount:sum"],
        )
        left = defaultdict(dict)
        for employee, project, task, day, amount in rows:
            left[employee.id, project.id, fields.Date.to_date(day)][task.id] = amount
        last_of = {}
        for shift in shifts.sorted(
            lambda each: (not each.task_id, each.start, each.id)
        ):
            room = shift.allocated_hours
            result[shift.id] = 0.0
            for day in days[shift]:
                pool = left[shift.employee_id.id, shift.project_id.id, day]
                for task_id in [shift.task_id.id] if shift.task_id else list(pool):
                    if task_id in pool:
                        last_of[
                            shift.employee_id.id, shift.project_id.id, day, task_id
                        ] = shift
                        part = min(room, pool[task_id])
                        pool[task_id] -= part
                        room -= part
                        result[shift.id] += part
        for (*key, task_id), shift in last_of.items():
            result[shift.id] += left[tuple(key)].pop(task_id)
        return result
