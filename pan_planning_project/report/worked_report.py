# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models
from odoo.tools import SQL


class PlanningWorkedReport(models.Model):
    """Planned and worked hours of a project in one table: a row for every shift and one for every timesheet line, each
    on its own day by the clock of the person."""

    _name = "pan.planning.worked.report"
    _description = "Planned and Worked Hours"
    _auto = False
    _order = "day desc, id"
    _depends = {
        "pan.planning.shift": [
            "allocated_hours",
            "company_id",
            "employee_id",
            "project_id",
            "resource_id",
            "start",
            "task_id",
        ],
        "account.analytic.line": [
            "company_id",
            "date",
            "employee_id",
            "project_id",
            "task_id",
            "unit_amount",
        ],
    }

    day = fields.Date("Date", readonly=True)
    employee_id = fields.Many2one("hr.employee", "Employee", readonly=True)
    project_id = fields.Many2one("project.project", "Project", readonly=True)
    task_id = fields.Many2one("project.task", "Task", readonly=True)
    company_id = fields.Many2one("res.company", "Company", readonly=True)
    planned_hours = fields.Float("Planned Hours", readonly=True)
    worked_hours = fields.Float("Worked Hours", readonly=True)
    difference = fields.Float("Difference", readonly=True)

    @property
    def _table_query(self):
        return SQL(
            """
            SELECT shift.id * 2 AS id,
                   (shift.start AT TIME ZONE 'UTC' AT TIME ZONE COALESCE(resource.tz, 'UTC'))::date AS day,
                   shift.employee_id, shift.project_id, shift.task_id, shift.company_id,
                   shift.allocated_hours AS planned_hours, 0.0 AS worked_hours, - shift.allocated_hours AS difference
              FROM pan_planning_shift shift
         LEFT JOIN resource_resource resource ON resource.id = shift.resource_id
             WHERE shift.project_id IS NOT NULL
         UNION ALL
            SELECT line.id * 2 + 1, line.date, line.employee_id, line.project_id, line.task_id, line.company_id,
                   0.0, line.unit_amount, line.unit_amount
              FROM account_analytic_line line
             WHERE line.project_id IS NOT NULL
            """
        )
