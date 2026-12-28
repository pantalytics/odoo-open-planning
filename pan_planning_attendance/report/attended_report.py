# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models
from odoo.tools import SQL


class PlanningAttendedReport(models.Model):
    """Planned hours next to the hours somebody was there, a row per person per day, by the clock of that person.

    A shift counts whole on the day it starts, as in the other reports. An attendance counts whole on the day of the
    shift it is about, which is the one it has most time in common with: who checks in at five to midnight, or at
    five past, was there for the same night. Only its first sixteen hours choose, from where Odoo calls it an error: who
    forgets to check out is not there for the shift of the next day. Without a shift it counts on the day of the check-in.

    Somebody is absent only when no attendance touches a shift of that day: a night cut in two is one attendance, whose
    hours are with one of the halves, and who worked it was there for both.
    """

    _name = "pan.planning.attended.report"
    _description = "Planned and Attended Hours"
    _auto = False
    _order = "day desc, employee_id"
    _rec_name = "employee_id"
    _depends = {
        "pan.planning.shift": [
            "allocated_hours",
            "employee_id",
            "resource_id",
            "start",
            "stop",
        ],
        "hr.attendance": [
            "check_in",
            "check_out",
            "employee_id",
            "in_mode",
            "out_mode",
            "worked_hours",
        ],
        "hr.employee": ["company_id", "resource_id"],
        "resource.resource": ["tz"],
    }

    employee_id = fields.Many2one("hr.employee", "Employee", readonly=True)
    department_id = fields.Many2one(related="employee_id.department_id")
    company_id = fields.Many2one("res.company", "Company", readonly=True)
    day = fields.Date("Date", readonly=True)
    week = fields.Date(readonly=True)
    planned_hours = fields.Float("Planned Hours", readonly=True)
    attended_hours = fields.Float("Attended Hours", readonly=True)
    difference = fields.Float("Difference", readonly=True)
    status = fields.Selection(
        [
            ("both", "Planned and There"),
            ("absent", "Planned, Not There"),
            ("extra", "There, Not Planned"),
            ("coming", "To Come"),
        ],
        "Status",
        readonly=True,
    )

    @property
    def _table_query(self):
        # Shifts and attendances meet on the days they touch: comparing each with each takes minutes for a year. The
        # lines are made once: a filter around the report made the database do so again for every person.
        # A shift of more than two days is rare, and SIGN tells the database so: it guesses a third of all.
        # An absence that Odoo writes down itself is a second long and technical on both sides: nobody was there.
        return SQL(
            """
            WITH people AS (
                SELECT employee.id, employee.company_id, COALESCE(resource.tz, 'UTC') AS tz
                  FROM hr_employee employee
                  JOIN resource_resource resource ON resource.id = employee.resource_id
            ), attendances AS (
                SELECT id, employee_id, check_in, worked_hours,
                       LEAST(COALESCE(check_out, %(now)s), check_in + INTERVAL '16 hours') AS until
                  FROM hr_attendance
                 WHERE NOT (COALESCE(in_mode, '') = 'technical' AND COALESCE(out_mode, '') = 'technical')
            ), shift_days AS (
                SELECT id, employee_id, start, stop, start::date + days.number AS touched
                  FROM pan_planning_shift
                  JOIN (VALUES (0), (1)) AS days (number) ON start::date + days.number <= stop::date
                 WHERE employee_id IS NOT NULL
             UNION ALL
                SELECT id, employee_id, start, stop, generate_series(start::date + 2, stop::date, '1 day')::date
                  FROM pan_planning_shift
                 WHERE employee_id IS NOT NULL AND SIGN(stop::date - start::date - 1) = 1
            ), shared_time AS MATERIALIZED (
                SELECT attendance.id, shift.id AS shift_id, shift.start,
                       LEAST(shift.stop, attendance.until) - GREATEST(shift.start, attendance.check_in) AS shared
                  FROM attendances attendance
                  JOIN (VALUES (0), (1)) AS days (number)
                    ON attendance.check_in::date + days.number <= attendance.until::date
                  JOIN shift_days shift
                    ON shift.employee_id = attendance.employee_id
                   AND shift.touched = attendance.check_in::date + days.number
                 WHERE shift.start < attendance.until AND shift.stop > attendance.check_in
            ), matches AS (
                SELECT DISTINCT ON (id) id, start
                  FROM shared_time
              ORDER BY id, shared DESC, start, shift_id
            ), attended_shifts AS (
                SELECT DISTINCT shift_id FROM shared_time
            ), lines AS MATERIALIZED (
                SELECT shift.employee_id, people.company_id,
                       (shift.start AT TIME ZONE 'UTC' AT TIME ZONE people.tz)::date AS day,
                       shift.start, shift.allocated_hours AS planned, NULL::numeric AS attended,
                       attended.shift_id IS NOT NULL AS is_there
                  FROM pan_planning_shift shift
                  JOIN people ON people.id = shift.employee_id
             LEFT JOIN attended_shifts attended ON attended.shift_id = shift.id
             UNION ALL
                SELECT attendance.employee_id, people.company_id,
                       (COALESCE(shift.start, attendance.check_in) AT TIME ZONE 'UTC' AT TIME ZONE people.tz)::date,
                       NULL, NULL, attendance.worked_hours, TRUE
                  FROM attendances attendance
                  JOIN people ON people.id = attendance.employee_id
             LEFT JOIN matches shift ON shift.id = attendance.id
            )
            SELECT lines.employee_id::bigint * 100000 + (lines.day - DATE '1900-01-01') AS id,
                   lines.employee_id, lines.company_id, lines.day,
                   date_trunc('week', lines.day)::date AS week,
                   COALESCE(sum(lines.planned), 0) AS planned_hours,
                   COALESCE(sum(lines.attended), 0) AS attended_hours,
                   COALESCE(sum(lines.attended), 0) - COALESCE(sum(lines.planned), 0) AS difference,
                   CASE WHEN bool_or(lines.is_there) AND count(lines.start) > 0 THEN 'both'
                        WHEN bool_or(lines.is_there) THEN 'extra'
                        WHEN min(lines.start) > %(now)s THEN 'coming'
                        ELSE 'absent' END AS status
              FROM lines
          GROUP BY lines.employee_id, lines.company_id, lines.day
            """,
            now=fields.Datetime.now(),
        )
