# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

import pytz

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import SQL, format_datetime, format_time

from ..tools import aware, hours, to_local, to_utc

PLANNER = "pan_planning.group_planner"
# A change to one of these is something the person has to hear about.
TOLD_FIELDS = {"start", "stop", "resource_id", "role_id", "note"}


class PlanningShift(models.Model):
    _name = "pan.planning.shift"
    _description = "Shift"
    _order = "start, id"

    resource_id = fields.Many2one(
        "resource.resource",
        "Resource",
        index=True,
        ondelete="restrict",
        domain="[('company_id', 'in', [company_id, False])]",
        help="Nobody: an open shift.",
    )
    resource_type = fields.Selection(related="resource_id.resource_type")
    employee_id = fields.Many2one(
        "hr.employee",
        "Employee",
        compute="_compute_employee",
        store=True,
        compute_sudo=True,
        index="btree_not_null",
    )
    department_id = fields.Many2one(
        "hr.department",
        "Department",
        compute="_compute_employee",
        store=True,
        compute_sudo=True,
    )
    manager_id = fields.Many2one(
        "hr.employee",
        "Manager",
        compute="_compute_employee",
        store=True,
        compute_sudo=True,
    )
    user_id = fields.Many2one(
        related="resource_id.user_id", store=True, index="btree_not_null"
    )
    company_id = fields.Many2one(
        "res.company",
        compute="_compute_company_id",
        store=True,
        readonly=False,
        required=True,
        index=True,
        precompute=True,
    )
    role_id = fields.Many2one(
        "pan.planning.role",
        "Role",
        compute="_compute_role_id",
        store=True,
        readonly=False,
        precompute=True,
        index="btree_not_null",
        group_expand="_group_expand_role_id",
    )
    color = fields.Integer(related="role_id.color")
    template_id = fields.Many2one(
        "pan.planning.template", "Template", ondelete="set null"
    )
    start = fields.Datetime("From", required=True, index=True)
    stop = fields.Datetime("To", required=True, index=True)
    allocated_hours = fields.Float(
        "Hours",
        compute="_compute_allocated_hours",
        inverse="_inverse_allocated_hours",
        store=True,
        readonly=False,
    )
    allocated_percentage = fields.Float("Percentage", default=100.0, digits=(16, 2))
    state = fields.Selection(
        [("draft", "Draft"), ("published", "Published")],
        default="draft",
        required=True,
        index=True,
    )
    to_resend = fields.Boolean(
        "Changed",
        copy=False,
        help="Changed after it was published, and not sent again yet.",
    )
    note = fields.Text("Note")
    planner_note = fields.Text("Planner Note", groups=PLANNER)
    properties = fields.Properties(
        "Properties",
        definition="role_id.shift_properties_definition",
        copy=True,
    )
    swap_requested = fields.Boolean("Swap Asked", copy=False)
    # Whom the shift was last told to, and when it was then.
    sent_resource_id = fields.Many2one(
        "resource.resource",
        "Sent To",
        copy=False,
        readonly=True,
        groups=PLANNER,
        index="btree_not_null",
    )
    sent_start = fields.Datetime(copy=False, readonly=True, groups=PLANNER)
    sent_stop = fields.Datetime(copy=False, readonly=True, groups=PLANNER)
    is_mine = fields.Boolean(compute="_compute_is_mine")
    times = fields.Char("When", compute="_compute_times")

    _check_moments = models.Constraint(
        "CHECK(stop > start)", "A shift ends after it starts."
    )
    _check_percentage = models.Constraint(
        "CHECK(allocated_percentage >= 0 AND allocated_percentage <= 1000)",
        "Use a percentage from 0 to 1000.",
    )

    # ------------------------------------------------------------------------------------------------- values

    @api.model
    def default_get(self, field_names):
        """On whole days a new shift gets the hours the person works that day, not those of the screen."""
        values = super().default_get(field_names)
        context = self.env.context
        resource_id, start, stop = (
            values.get(name) for name in ("resource_id", "start", "stop")
        )
        if (
            start
            and stop
            and resource_id
            and context.get("pan_gantt_scale", "day") != "day"
        ):
            resource = self.env["resource.resource"].browse(resource_id)
            adjusted = resource._adjust_to_calendar(
                aware(start), aware(stop), compute_leaves=False
            )[resource]
            if all(adjusted) and adjusted[0] < adjusted[1]:
                values["start"], values["stop"] = (
                    m.astimezone(pytz.utc).replace(tzinfo=None) for m in adjusted
                )
        return values

    @api.depends("resource_id")
    def _compute_employee(self):
        for shift in self:
            employee = shift.resource_id.with_context(active_test=False).employee_id[:1]
            shift.employee_id = employee
            shift.department_id = employee.department_id
            shift.manager_id = employee.parent_id

    @api.depends("resource_id")
    def _compute_company_id(self):
        for shift in self:
            shift.company_id = (
                shift.resource_id.company_id or shift.company_id or self.env.company
            )

    @api.depends("resource_id")
    def _compute_role_id(self):
        for shift in self:
            roles = shift.resource_id.pan_role_ids
            if shift.resource_id and not (
                shift.role_id and (not roles or shift.role_id in roles)
            ):
                shift.role_id = shift.resource_id.pan_default_role_id or shift.role_id

    @api.depends_context("uid")
    @api.depends("user_id")
    def _compute_is_mine(self):
        for shift in self:
            shift.is_mine = shift.user_id == self.env.user

    @api.depends_context("tz", "lang")
    @api.depends("start", "stop")
    def _compute_times(self):
        for shift in self:
            tz = self.env.context.get("tz") or self.env.user.tz or "UTC"
            shift.times = shift.start and shift.stop and shift._get_times(tz)

    @api.depends("resource_id", "role_id")
    def _compute_display_name(self):
        for shift in self:
            names = [
                shift.resource_id.name or self.env._("Open Shift"),
                shift.role_id.name,
            ]
            shift.display_name = ", ".join(filter(None, names))

    @api.onchange("template_id")
    def _onchange_template_id(self):
        template = self.template_id
        if template:
            tz = self._get_tz()
            day = to_local(self.start or fields.Datetime.now(), tz).date()
            self.start, self.stop = (
                to_utc(wall, tz) for wall in template._get_wall_times(day)
            )
            self.role_id = template.role_id or self.role_id

    @api.onchange("start")
    def _onchange_start(self):
        if self.start and self.stop and self.stop <= self.start:
            length = (
                self._origin.stop - self._origin.start
                if self._origin
                else timedelta(hours=8)
            )
            self.stop = self.start + length

    def _get_tz(self):
        """The clock a shift is planned by: of its resource, or of who plans it."""
        self.ensure_one()
        return (
            self.resource_id.tz
            or self.env.user.tz
            or self.company_id.resource_calendar_id.tz
            or "UTC"
        )

    def _get_times(self, tz, lang_code=None):
        """When, in words: Monday 4 January, 9:00 - 17:00."""
        self.ensure_one()
        start, stop = (to_local(moment, tz) for moment in (self.start, self.stop))
        time = [
            format_time(self.env, m, tz=tz, time_format="short", lang_code=lang_code)
            for m in (self.start, self.stop)
        ]
        day = format_datetime(
            self.env, self.start, tz=tz, dt_format="EEEE d MMMM", lang_code=lang_code
        )
        if (stop - start) < timedelta(days=1):
            return f"{day}, {time[0]} - {time[1]}"
        last = format_datetime(
            self.env, self.stop, tz=tz, dt_format="EEEE d MMMM", lang_code=lang_code
        )
        return f"{day}, {time[0]} - {last}, {time[1]}"

    # -------------------------------------------------------------------------------------------------- hours

    @api.depends("start", "stop", "resource_id", "allocated_percentage")
    def _compute_allocated_hours(self):
        base = self._get_full_hours()
        for shift in self:
            shift.allocated_hours = round(
                base[shift] * shift.allocated_percentage / 100, 2
            )

    def _inverse_allocated_hours(self):
        base = self._get_full_hours()
        for shift in self:
            if base[shift]:
                shift.allocated_percentage = round(
                    shift.allocated_hours / base[shift] * 100, 2
                )

    def _get_full_hours(self):
        """Hours of work in a shift at 100%: its length without the breaks of the calendar, and for one of more than
        a day the working hours in it."""
        result = dict.fromkeys(self, 0.0)
        dated = self.filtered(
            lambda shift: shift.start and shift.stop and shift.stop > shift.start
        )
        # Per month, so that a few shifts far apart do not ask for years of calendars.
        for shifts in dated.grouped(
            lambda shift: (shift.start.year, shift.start.month)
        ).values():
            start, stop = min(shifts.mapped("start")), max(shifts.mapped("stop"))
            resources = shifts.resource_id._origin
            work, breaks = (
                resources._pan_get_work(start, stop) if resources else ({}, {})
            )
            for shift in shifts:
                a, b = aware(shift.start), aware(shift.stop)
                calendar = shift.resource_id._origin.id
                length = hours(b - a)
                if length <= 24:
                    off = (
                        _overlap(breaks[calendar], a, b)
                        if calendar
                        else shift._get_company_hours(a, b, lunch=True)
                    )
                    result[shift] = length - off if off < length else length
                elif calendar and not shift.resource_id._origin.sudo()._is_flexible():
                    result[shift] = _overlap(work[calendar], a, b)
                elif not calendar:
                    result[shift] = shift._get_company_hours(a, b)
                else:
                    per_day = (
                        shift.resource_id._origin.sudo().calendar_id.hours_per_day or 8
                    )
                    result[shift] = min(length, length / 24 * per_day)
        return result

    def _get_company_hours(self, start, stop, lunch=False):
        calendar = self.company_id.sudo().resource_calendar_id
        if not calendar or calendar.flexible_hours:
            return 0.0 if lunch else hours(stop - start) / 3
        return _overlap(
            calendar._attendance_intervals_batch(start, stop, lunch=lunch)[False],
            start,
            stop,
        )

    # --------------------------------------------------------------------------------------------------- crud

    @api.model
    def _get_copied_fields(self):
        """What a copied or repeated shift takes over. A module that adds something to a shift adds it here."""
        return [
            "resource_id",
            "company_id",
            "role_id",
            "template_id",
            "allocated_percentage",
            "note",
            "planner_note",
            "properties",
        ]

    def _get_copied_values(self):
        self.ensure_one()
        shift = self.sudo()
        values = {
            name: shift._fields[name].convert_to_write(shift[name], shift)
            for name in self._get_copied_fields()
            if name != "properties"
        }
        values["properties"] = shift.read(["properties"], load=False)[0]["properties"]
        if shift.resource_id and not shift.resource_id.active:
            values["resource_id"] = False
        return values

    @api.model_create_multi
    def create(self, vals_list):
        repeats = [self._pop_repeat_values(vals) for vals in vals_list]
        shifts = super().create(vals_list)
        for shift, repeat in zip(shifts, repeats, strict=True):
            if repeat.get("is_repeated"):
                shift._start_repeat(repeat)
        return shifts

    def write(self, vals):
        vals = dict(vals)
        scope = (
            vals.pop("repeat_scope", None)
            or self.env.context.get("repeat_scope")
            or "this"
        )
        repeat = self._pop_repeat_values(vals)
        if repeat or (scope == "later" and self.repeat_id):
            return self._write_repeated(vals, repeat, scope)
        return self._write_shifts(vals)

    def _write_shifts(self, vals):
        """A plain write, and what follows from it for who was told about the shift."""
        if not vals:
            return True
        vals = dict(vals)
        if vals.get("resource_id") and "swap_requested" not in vals:
            vals["swap_requested"] = False
        before = (
            {shift: shift._get_told_values() for shift in self}
            if TOLD_FIELDS & set(vals)
            else {}
        )
        result = super().write(vals)
        changed = self.filtered(
            lambda shift: (
                shift in before
                and shift.state == "published"
                and before[shift] != shift._get_told_values()
            )
        )
        if changed and "to_resend" not in vals:
            super(PlanningShift, changed).write({"to_resend": True})
        if not self.env.context.get("pan_planning_generating"):
            single = self.filtered(
                lambda shift: shift.repeat_id and not shift.repeat_changed
            )
            if single and set(
                self._get_copied_fields() + ["start", "stop", "allocated_hours"]
            ) & set(vals):
                super(PlanningShift, single).write({"repeat_changed": True})
        return result

    def _get_told_values(self):
        self.ensure_one()
        return [self[name] for name in sorted(TOLD_FIELDS)]

    def copy_data(self, default=None):
        """A copy is a draft on its own."""
        default = {
            "state": "draft",
            "repeat_id": False,
            "repeat_index": 0,
            **(default or {}),
        }
        return super().copy_data(default)

    @api.ondelete(at_uninstall=False)
    def _unlink_tell(self):
        """Who was told about a shift that is still to come hears that it is gone."""
        now = fields.Datetime.now()
        told = self.sudo().filtered(
            lambda shift: (
                shift.sent_resource_id and shift.sent_stop and shift.sent_stop > now
            )
        )
        self.env["pan.planning.cancelled"].sudo().create(
            [
                {
                    "company_id": shift.company_id.id,
                    "resource_id": shift.sent_resource_id.id,
                    "role_id": shift.role_id.id,
                    "start": shift.sent_start,
                    "stop": shift.sent_stop,
                }
                for shift in told
            ]
        )

    def unlink(self):
        if self.env.context.get("repeat_scope") == "later" and self.repeat_id:
            self.check_access("unlink")
            return self._unlink_later()
        return super().unlink()

    def _claim(self):
        """Take the rows for this transaction. Another one that works on them is waited for, and what it changed makes
        this one start over with fresh values, as Odoo does with a request that the database cannot put in order."""
        if self:
            self.flush_recordset()
            self.env.cr.execute(
                SQL(
                    "UPDATE %(table)s SET id = id WHERE id IN (SELECT id FROM %(table)s WHERE id IN %(ids)s ORDER BY id FOR UPDATE)",
                    table=SQL.identifier(self._table),
                    ids=tuple(self.ids),
                )
            )
            self.invalidate_recordset()

    def action_reset_to_draft(self):
        self.write({"state": "draft", "to_resend": False})

    @api.constrains("start", "stop")
    def _check_length(self):
        if any(shift.stop - shift.start > timedelta(days=366) for shift in self):
            raise ValidationError(self.env._("A shift is at most a year long."))

    @api.constrains("resource_id", "company_id")
    def _check_company(self, fnames=None):
        for shift in self:
            company = shift.resource_id.company_id
            if company and company != shift.company_id:
                raise ValidationError(
                    self.env._("%s works for another company.", shift.resource_id.name)
                )


def _overlap(intervals, start, stop):
    """Hours of the intervals inside a period."""
    return sum(max(0.0, hours(min(b, stop) - max(a, start))) for a, b, __ in intervals)
