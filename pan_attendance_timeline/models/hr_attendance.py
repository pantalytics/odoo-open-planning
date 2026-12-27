# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain
from odoo.tools import SQL

OFFICER = "hr_attendance.group_hr_attendance_officer"
# Which field of an employee a filter on attendances is about.
EMPLOYEE_FIELDS = {
    "employee_id": "id",
    "department_id": "department_id",
    "manager_id": "parent_id",
}
COMPARE = {
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
}


class HrAttendance(models.Model):
    """The timeline changes attendances with Odoo's own write: who may change which, and the extra hours, are up to
    Odoo."""

    _inherit = "hr.attendance"

    pan_stop = fields.Datetime(
        "Until",
        compute="_compute_pan_stop",
        search="_search_pan_stop",
        readonly=False,
        help="The check-out, and until then now.",
        export_string_translation=False,
    )

    @api.depends("check_out")
    def _compute_pan_stop(self):
        now = fields.Datetime.now()
        for attendance in self:
            attendance.pan_stop = attendance.check_out or now

    def _search_pan_stop(self, operator, value):
        if operator not in COMPARE:
            return NotImplemented
        found = Domain("check_out", operator, value)
        if COMPARE[operator](fields.Datetime.now(), fields.Datetime.to_datetime(value)):
            found |= Domain("check_out", "=", False)
        return found

    def _field_to_sql(self, alias, field_expr, query=None):
        """In the database it is the check-out or now too, so that a view can sort on it."""
        if field_expr != "pan_stop":
            return super()._field_to_sql(alias, field_expr, query)
        return SQL(
            "COALESCE(%s, %s)",
            super()._field_to_sql(alias, "check_out", query),
            fields.Datetime.now(),
        )

    @api.model
    def default_get(self, fields_list):
        """The end of the spot that somebody drew on the timeline."""
        values = super().default_get(fields_list)
        stop = self.env.context.get("default_pan_stop")
        if stop and "check_out" in fields_list and not values.get("check_out"):
            values["check_out"] = fields.Datetime.to_datetime(stop)
        return values

    # ---------------------------------------------------------------------------------------------- timeline

    def pan_gantt_write(self, vals, seen):
        """In one write, as Odoo checks every write for a check-out before the check-in. Somebody who is still there
        gets no check-out from a drag."""
        vals = dict(vals)
        stop = vals.pop("pan_stop", None)
        self.check_access("write")
        if all(attendance.check_out for attendance in self):
            if stop:
                vals["check_out"] = stop
        elif "check_in" not in vals:
            if stop:
                raise UserError(
                    self.env._("Check out first, or open it to fill in Check Out.")
                )
        elif fields.Datetime.to_datetime(vals["check_in"]) > fields.Datetime.now():
            raise UserError(
                self.env._("Somebody who is there has not checked in later than now.")
            )
        return super().pan_gantt_write(vals, seen)

    def _pan_gantt_check_seen(self, seen):
        """Now is later than when the screen was read."""
        for attendance in self:
            known = dict(seen)
            if not attendance.check_out:
                known.pop("pan_stop", None)
            super(HrAttendance, attendance)._pan_gantt_check_seen(known)

    @api.model
    def _pan_gantt_rows(self, field_name, domain, start, stop):
        """Everybody whose attendances the user handles, also who was not there. A filter on people counts for them
        too; with one on attendances, such as Errors, only who has one is there."""
        if field_name != "employee_id":
            return super()._pan_gantt_rows(field_name, domain, start, stop)
        if not self.env.user.has_group(OFFICER):
            return None
        is_about_people = True

        def translate(condition):
            nonlocal is_about_people
            name, __, path = condition.field_expr.partition(".")
            if name in ("check_in", "date"):
                # The period is on the screen.
                return Domain.TRUE
            if name not in EMPLOYEE_FIELDS:
                is_about_people = False
                return Domain.TRUE
            name = EMPLOYEE_FIELDS[name]
            if path:
                name = path if name == "id" else f"{name}.{path}"
            elif name == "id" and "like" in condition.operator:
                name = "name"
            return Domain(name, condition.operator, condition.value)

        people = Domain(domain).map_conditions(translate)
        if not is_about_people:
            return None
        people &= Domain("company_id", "in", self.env.companies.ids)
        if not self.env.user.has_group("hr_attendance.group_hr_attendance_user"):
            people &= Domain("attendance_manager_id", "=", self.env.uid)
        employees = self.env["hr.employee"].search(people, order="name, id")
        return [
            {"id": employee.id, "name": employee.name} for employee in employees.sudo()
        ]

    @api.model
    def _pan_gantt_row_info(self, field_name, values, start, stop):
        info = super()._pan_gantt_row_info(field_name, values, start, stop)
        if field_name != "employee_id":
            return info
        employees = values.sudo()
        times = employees.resource_id._pan_get_row_info(start, stop)
        for employee in employees:
            info[employee.id] = {
                **info.get(employee.id, {}),
                "image": f"/web/image/hr.employee.public/{employee.id}/avatar_128",
                **times.get(employee.resource_id.id, {}),
            }
        return info
