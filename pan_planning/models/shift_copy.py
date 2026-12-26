# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain

from ..tools import to_local, to_utc


class PlanningShift(models.Model):
    _inherit = "pan.planning.shift"

    # A shift is copied to another week once, whatever is clicked how often.
    copied_from_id = fields.Many2one(
        "pan.planning.shift",
        copy=False,
        readonly=True,
        index="btree_not_null",
        ondelete="set null",
    )
    copied_weeks = fields.Integer(copy=False, readonly=True)

    _copied_once = models.Constraint(
        "UNIQUE(copied_from_id, copied_weeks)",
        "This shift was already copied to that week.",
    )

    @api.model
    def action_copy_previous_week(self):
        """From the timeline: the week before the one on the screen, with its filter."""
        context = self.env.context
        if context.get("pan_gantt_scale") != "week":
            raise UserError(self.env._("Show a week first."))
        copies = self._copy_week(
            fields.Date.to_date(context["pan_gantt_first_day"]),
            context.get("pan_gantt_domain") or [],
        )
        if copies:
            message = self.env._("%s shifts copied.", len(copies))
        else:
            message = self.env._("Nothing to copy.")
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {"type": "success" if copies else "warning", "message": message},
        }

    @api.model
    def _copy_week(self, first_day, domain=(), weeks=1):
        """Copy the shifts that start in the seven days that are ``weeks`` before ``first_day``, as drafts on the same
        day of the week at the same time on the clock.

        Left out are shifts of a repeat that itself comes to the new week, and shifts that were copied there before.
        """
        self.check_access("create")
        first_source = first_day - timedelta(weeks=weeks)
        midnight = fields.Datetime.to_datetime(first_source)
        # A day around it, as every resource has its own clock.
        period = Domain("start", ">=", midnight - timedelta(days=1)) & Domain(
            "start", "<", midnight + timedelta(days=8)
        )
        shifts = self.search(
            Domain(domain) & period & Domain("company_id", "in", self.env.companies.ids)
        )
        shifts._claim()
        clocks = {shift: shift._get_tz() for shift in shifts}
        shifts = shifts.filtered(
            lambda shift: (
                first_source
                <= to_local(shift.start, clocks[shift]).date()
                < first_source + timedelta(days=7)
            )
        )
        done = (
            self.sudo()
            .search(
                [("copied_from_id", "in", shifts.ids), ("copied_weeks", "=", weeks)]
            )
            .copied_from_id
        )
        runs = defaultdict(bool)
        for repeat in shifts.sudo().repeat_id:
            tz = repeat.tz
            days = (
                fields.Datetime.to_datetime(day)
                for day in (first_day, first_day + timedelta(days=7))
            )
            runs[repeat.id] = repeat._runs_between(*(to_utc(day, tz) for day in days))
        vals_list = []
        for shift in shifts - done:
            if runs[shift.sudo().repeat_id.id]:
                continue
            tz = clocks[shift]
            start, stop = (
                to_utc(to_local(moment, tz) + timedelta(weeks=weeks), tz)
                for moment in (shift.start, shift.stop)
            )
            vals_list.append(
                {
                    **shift._get_copied_values(),
                    "start": start,
                    "stop": max(stop, start + timedelta(minutes=1)),
                    "copied_from_id": shift.id,
                    "copied_weeks": weeks,
                }
            )
        return self.create(vals_list)
