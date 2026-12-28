# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime, time, timedelta

from odoo import api, fields, models
from odoo.exceptions import ValidationError

from ..tools import to_local, to_utc


class PlanningShift(models.Model):
    """What a shift template does: fill a shift, be made of one, and fill several days at once."""

    _inherit = "pan.planning.shift"

    template_role_ids = fields.Many2many(
        "pan.planning.role", compute="_compute_template_role_ids"
    )
    # What the template on the form filled in, so that another one takes only that away: {field name: id}.
    # "until": the last day of what was dragged, before the first template made it one day.
    template_filled = fields.Json(compute="_compute_template_filled")
    fill_until = fields.Date(
        "Every Day Until",
        store=False,
        help="Saving makes a shift on each of these days.",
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

    def _compute_template_filled(self):
        for shift in self:
            saved = shift._origin
            template = saved.template_id
            shift.template_filled = {
                name: template[name].id
                for name in template._get_shift_fields()
                if template[name] and template[name] == saved[name]
            }

    @api.onchange("template_id")
    def _onchange_template_id(self):
        """What the planner or the row chose stays; what the template before this one filled in goes with it."""
        template = self.template_id
        before, filled = self.template_filled or {}, {}
        self.fill_until = False
        if template:
            tz = self._get_tz()
            day = to_local(self.start or fields.Datetime.now(), tz).date()
            filled["until"] = before.get("until") or self._get_dragged_until()
            if template.duration_days == 1:
                self.fill_until = filled["until"]
            self.start, self.stop = (
                to_utc(wall, tz) for wall in template._get_wall_times(day)
            )
        for name in template._get_shift_fields():
            if self._is_chosen(name, before):
                continue
            if template[name]:
                self[name] = template[name]
                filled[name] = template[name]._origin.id
            elif name in before:
                self[name] = self._get_value_without_template(name)
        self.template_filled = filled

    def _get_dragged_until(self):
        """The last day of a new shift over more days, as text, or its first when it is not."""
        if self._origin.id or not (self.start and self.stop):
            return False
        tz = self._get_tz()
        if self.stop - self.start <= timedelta(days=1):
            return False
        last = to_local(self.stop, tz) - timedelta(seconds=1)
        return fields.Date.to_string(last.date())

    @api.model_create_multi
    def create(self, vals_list):
        """With a template a drag over more days makes the same shift on every one of them."""
        fills = [vals.pop("fill_until", None) for vals in vals_list]
        # The plain create takes what it needs out of the values.
        wanted = [dict(vals) for vals in vals_list]
        shifts = super().create(vals_list)
        more = []
        for shift, until, vals in zip(shifts, fills, wanted, strict=True):
            if not until:
                continue
            tz = shift._get_tz()
            start, stop = (to_local(at, tz) for at in (shift.start, shift.stop))
            days = (fields.Date.to_date(until) - start.date()).days
            if days > 365:
                raise ValidationError(self.env._("Choose at most a year."))
            for number in range(1, days + 1):
                day = timedelta(days=number)
                first, last = to_utc(start + day, tz), to_utc(stop + day, tz)
                last = max(last, first + timedelta(minutes=1))
                more.append({**vals, "start": first, "stop": last})
        if more:
            self.create(more)
        return shifts

    def _is_chosen(self, name, filled):
        """Whether the planner or the row gave this field its value, and not the template before or the person."""
        value = self[name]._origin
        if not value or value.id == filled.get(name):
            return False
        return (
            value != self._get_value_without_template(name)
            or self.env.context.get(f"default_{name}") == value.id
        )

    def _get_value_without_template(self, name):
        if name == "role_id":
            return self.resource_id.pan_default_role_id._origin
        return self[name].browse()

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
    def action_fill_rows(self, values, rows):
        """From the timeline: the same shifts in the chosen days of several rows, all of them or none.

        :param values: what the planner filled in
        :param rows: ``[[{field of the row: value}, [days]]]``
        """
        self.check_access("create")
        ids = []
        for row, days in rows:
            own = {name: id_ for name, id_ in row.items() if self._is_writable(name)}
            rest = {f"default_{name}": id_ for name, id_ in row.items()}
            # Such as an order: the shift finds its line, as with New on that row.
            shifts = self.with_context(**rest)
            ids += shifts.action_create_days({**values, **own}, days)
        return ids

    @api.model
    def _is_writable(self, name):
        return name in self._fields and not self._fields[name].readonly

    @api.model
    def action_create_days(self, values, days):
        """From the calendar: the same shift on every one of these days, at the times of the template, else at the
        hours the person works then.

        :param values: what the planner filled in
        :param days: dates, as text
        """
        self.check_access("create")
        # What was left empty comes from the person, as on the form.
        values = {name: value for name, value in values.items() if value}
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
