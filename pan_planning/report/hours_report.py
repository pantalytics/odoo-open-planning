# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models, tools


class PlanningHoursReport(models.Model):
    """Planned hours next to the hours of the contract, per person per week.

    A shift counts in the week it starts in, Monday to Sunday by the clock of the person.
    """

    _name = "pan.planning.hours.report"
    _description = "Planned and Contract Hours"
    _auto = False
    _order = "week desc, resource_id"
    _rec_name = "resource_id"

    resource_id = fields.Many2one("resource.resource", "Resource", readonly=True)
    employee_id = fields.Many2one("hr.employee", "Employee", readonly=True)
    department_id = fields.Many2one("hr.department", "Department", readonly=True)
    company_id = fields.Many2one("res.company", "Company", readonly=True)
    week = fields.Date(readonly=True)
    shift_count = fields.Integer("Shifts", readonly=True)
    planned_hours = fields.Float("Planned Hours", readonly=True)
    published_hours = fields.Float("Published Hours", readonly=True)
    contract_hours = fields.Float("Contract Hours", readonly=True)
    difference = fields.Float("Difference", readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(
            """
            CREATE VIEW pan_planning_hours_report AS (
                WITH weeks AS (
                    SELECT shift.resource_id,
                           shift.company_id,
                           date_trunc('week', shift.start AT TIME ZONE 'UTC' AT TIME ZONE resource.tz)::date AS week,
                           min(shift.id) AS id,
                           max(shift.employee_id) AS employee_id,
                           max(shift.department_id) AS department_id,
                           count(*) AS shift_count,
                           sum(shift.allocated_hours) AS planned_hours,
                           sum(shift.allocated_hours) FILTER (WHERE shift.state = 'published') AS published_hours
                      FROM pan_planning_shift shift
                      JOIN resource_resource resource ON resource.id = shift.resource_id
                     WHERE resource.resource_type = 'user'
                  GROUP BY 1, 2, 3
                )
                SELECT weeks.id, weeks.resource_id, weeks.employee_id, weeks.department_id, weeks.company_id, weeks.week,
                       weeks.shift_count, weeks.planned_hours,
                       coalesce(weeks.published_hours, 0) AS published_hours,
                       coalesce(calendar.hours_per_week, 0) AS contract_hours,
                       weeks.planned_hours - coalesce(calendar.hours_per_week, 0) AS difference
                  FROM weeks
                  JOIN resource_resource resource ON resource.id = weeks.resource_id
             LEFT JOIN resource_calendar calendar ON calendar.id = resource.calendar_id
            )
            """
        )
