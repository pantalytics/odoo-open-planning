# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime, time, timedelta

from odoo import api, fields, models

from ..tools import to_local, to_utc


class PlanningShift(models.Model):
    """What a shift template does: fill a shift, be made of one, and fill several days at once."""

    _inherit = "pan.planning.shift"

    template_role_ids = fields.Many2many(
        "pan.planning.role", compute="_compute_template_role_ids"
    )
    save_as_template = fields.Boolean(
        "Save as Template",
        compute="_compute_save_as_template",
        inverse="_inverse_save_as_template",
        groups="pan_planning.group_manager",
    )

    @api.depends("resource_id", "role_id")
    def _compute_template_role_ids(self):
        """The roles whose templates fit: those of the person and of the shift, else all."""
        every = self.env["pan.planning.role"].search([])
        for shift in self:
            shift.template_role_ids = (
                shift.resource_id.pan_role_ids | shift.role_id or every
            )

    def _compute_save_as_template(self):
        self.save_as_template = False

    def _inverse_save_as_template(self):
        for shift in self.filtered("save_as_template"):
            template = shift._get_or_make_template()
            # A shift of a repeat that only gets its template is not changed by itself.
            shift.with_context(pan_planning_generating=True)._write_shifts(
                {"template_id": template.id}
            )

    def _get_or_make_template(self):
        """The template with these times and what else a template says of a shift."""
        self.ensure_one()
        tz = self._get_tz()
        start, stop = (
            to_local(moment, tz).replace(second=0, microsecond=0)
            for moment in (self.start, self.stop)
        )
        Template = self.env["pan.planning.template"]
        same = {name: self[name].id for name in Template._get_shift_fields()}
        for template in Template.search(
            [(name, "=", id_) for name, id_ in same.items()]
        ):
            if template._get_wall_times(start.date()) == (start, stop):
                return template
        days = (stop.date() - start.date()).days
        # Until the next day but not longer than a day is one night.
        is_night = days == 1 and stop.time() <= start.time()
        return Template.create(
            {
                **same,
                "start_time": start.hour + start.minute / 60,
                "end_time": stop.hour + stop.minute / 60,
                "duration_days": 1 if is_night else days + 1,
            }
        )

    @api.model
    def action_create_days(self, values, days):
        """From the calendar: the same shift on every one of these days, at the times of the template, else at the
        hours the person works then.

        :param values: what the planner filled in
        :param days: dates, as text
        """
        self.check_access("create")
        shift = self.new(values)
        template, resource, tz = (
            shift.template_id._origin,
            shift.resource_id._origin,
            shift._get_tz(),
        )
        for name in template._get_shift_fields() if template else ():
            if template[name] and not values.get(name):
                values = {**values, name: template[name].id}
        vals_list = []
        for day in sorted({fields.Date.to_date(day) for day in days}):
            if template:
                start, stop = (to_utc(at, tz) for at in template._get_wall_times(day))
            else:
                start, stop = (
                    to_utc(datetime.combine(day, time(hour)), tz) for hour in (9, 17)
                )
                if resource:
                    start, stop = self._get_usual_times(resource, start, stop)
            stop = max(stop, start + timedelta(minutes=1))
            vals_list.append({**values, "start": start, "stop": stop})
        return self.create(vals_list).ids
