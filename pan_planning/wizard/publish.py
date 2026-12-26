# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime, time, timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain

from ..tools import to_utc, week_start


class PlanningPublish(models.TransientModel):
    _name = "pan.planning.publish"
    _description = "Publish Shifts"

    first_day = fields.Date(
        "From",
        default=lambda self: (
            week_start(fields.Date.context_today(self)) + timedelta(days=7)
        ),
    )
    last_day = fields.Date(
        "To",
        default=lambda self: (
            week_start(fields.Date.context_today(self)) + timedelta(days=13)
        ),
    )
    shift_ids = fields.Many2many("pan.planning.shift", string="Selected Shifts")
    domain = fields.Json(
        "Filter", help="The filter of the timeline it was opened from."
    )
    include_open = fields.Boolean(
        "Mail Open Shifts", help="Everybody who can take an open shift gets a mail."
    )
    note = fields.Text("Message")
    shift_count = fields.Integer("Shifts", compute="_compute_counts")
    open_count = fields.Integer("Open Shifts", compute="_compute_counts")
    person_count = fields.Integer("People", compute="_compute_counts")
    without_email = fields.Char("Without Email", compute="_compute_counts")
    conflict_count = fields.Integer("Conflicts", compute="_compute_counts")

    def _get_period(self):
        tz = self.env.user.tz or "UTC"
        first = to_utc(datetime.combine(self.first_day, time.min), tz)
        return first, to_utc(
            datetime.combine(self.last_day + timedelta(days=1), time.min), tz
        )

    def _get_shifts(self):
        """What there is to publish, also a shift that was moved out of the period since it was sent."""
        self.ensure_one()
        waiting = Domain("state", "=", "draft") | Domain("to_resend", "=", True)
        if self.shift_ids:
            return self.shift_ids._origin.filtered_domain(waiting)
        if not self.first_day or not self.last_day or self.last_day < self.first_day:
            return self.env["pan.planning.shift"]
        start, stop = self._get_period()
        here = Domain("start", ">=", start) & Domain("start", "<", stop)
        here |= Domain("sent_start", ">=", start) & Domain("sent_start", "<", stop)
        return self.env["pan.planning.shift"].search(
            waiting
            & here
            & Domain(self.domain or [])
            & Domain("company_id", "in", self.env.companies.ids)
        )

    def _get_cancelled(self):
        cancelled = self.env["pan.planning.cancelled"]
        if self.shift_ids or not self.first_day or not self.last_day:
            return cancelled
        start, stop = self._get_period()
        domain = (
            Domain("start", ">=", start)
            & Domain("start", "<", stop)
            & Domain("company_id", "in", self.env.companies.ids)
        )
        if self.domain:
            people = self.env["pan.planning.shift"]._get_resource_domain(self.domain)
            domain &= Domain("resource_id", "any", people)
        return cancelled.search(domain)

    @api.depends("first_day", "last_day", "shift_ids", "domain")
    def _compute_counts(self):
        for wizard in self:
            shifts, cancelled = wizard._get_shifts(), wizard._get_cancelled()
            now = fields.Datetime.now()
            people = shifts.filtered(lambda shift: shift.stop > now).resource_id
            people |= shifts.filtered(
                lambda shift: shift.sent_stop and shift.sent_stop > now
            ).sent_resource_id
            people |= cancelled.resource_id
            people = people.filtered(lambda resource: resource.resource_type == "user")
            wizard.shift_count = len(shifts)
            wizard.open_count = len(
                shifts.filtered(lambda shift: not shift.resource_id)
            )
            wizard.person_count = len(people)
            wizard.without_email = ", ".join(
                person.name for person in people if not person._pan_get_email()
            )
            wizard.conflict_count = len(shifts.filtered("has_conflict"))

    def action_publish(self):
        self.ensure_one()
        period = (False, False) if self.shift_ids else (self.first_day, self.last_day)
        sendings = self._get_shifts()._publish(
            self._get_cancelled(), self.note, self.include_open, period
        )
        if not sendings:
            raise UserError(self.env._("Nothing to publish."))
        lines = sendings.sudo().line_ids
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "success",
                "message": self.env._(
                    "%(shifts)s shifts published, %(mails)s people mailed.",
                    shifts=sum(sendings.mapped("shift_count")),
                    mails=len(lines.filtered("is_mailed")),
                ),
                "next": {"type": "ir.actions.act_window_close"},
            },
        }
