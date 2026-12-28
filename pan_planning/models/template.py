# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime, time, timedelta

from odoo import api, fields, models
from odoo.fields import Domain
from odoo.tools import format_duration


class PlanningTemplate(models.Model):
    _name = "pan.planning.template"
    _description = "Shift Template"
    _order = "sequence, id"

    name = fields.Char(compute="_compute_name", search="_search_name")
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    role_id = fields.Many2one("pan.planning.role", "Role", index="btree_not_null")
    start_time = fields.Float("From", required=True, default=9.0)
    end_time = fields.Float(
        "To", required=True, default=17.0, help="Not after the start: the next day."
    )
    duration_days = fields.Integer("Days", required=True, default=1)

    _check_times = models.Constraint(
        "CHECK(start_time >= 0 AND start_time < 24 AND end_time >= 0 AND end_time < 24)",
        "A time is from 0:00 to 23:59.",
    )
    _check_days = models.Constraint(
        "CHECK(duration_days BETWEEN 1 AND 366)", "A template is for 1 to 366 days."
    )

    @api.depends("start_time", "end_time", "duration_days", "role_id.name")
    def _compute_name(self):
        for template in self:
            name = f"{format_duration(template.start_time)} - {format_duration(template.end_time)}"
            if template.duration_days > 1:
                name = self.env._(
                    "%(times)s, %(days)s days", times=name, days=template.duration_days
                )
            details = ", ".join(template._get_details())
            template.name = f"{name} {details}" if details else name

    def _get_details(self):
        """What the name says besides the times."""
        return [self.role_id.name] if self.role_id else []

    @api.model
    def _get_shift_fields(self):
        """What a template gives a shift besides the times: fields with the same name on both. A module that adds
        something to a template adds it here."""
        return ["role_id"]

    @api.model
    def _search_name(self, operator, value):
        """The name is made of the times and the role, in the language of who reads it; there are a few dozen at most."""
        if operator in Domain.NEGATIVE_OPERATORS:
            return NotImplemented
        templates = self.with_context(active_test=False).search([])
        field = self._fields["name"]
        return Domain(
            "id",
            "in",
            templates.filtered(
                field.filter_function(templates, "name", operator, value)
            ).ids,
        )

    @api.depends("name")
    def _compute_display_name(self):
        for template in self:
            template.display_name = template.name

    def _get_wall_times(self, day):
        """Start and stop on the clock for a shift that starts on ``day``."""
        self.ensure_one()
        minutes = [round(value * 60) for value in (self.start_time, self.end_time)]
        midnight = datetime.combine(day, time.min)
        start, stop = (midnight + timedelta(minutes=value) for value in minutes)
        stop += timedelta(days=self.duration_days - 1)
        return start, stop if stop > start else stop + timedelta(days=1)
