# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import Counter, defaultdict
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command, Domain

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
    # The copies of the whole shift this one was cut from: they stand for this part too.
    whole_copy_ids = fields.Many2many(
        "pan.planning.shift",
        "pan_planning_shift_whole_copy_rel",
        "shift_id",
        "copy_id",
        copy=False,
        readonly=True,
    )

    _copied_once = models.Constraint(
        "UNIQUE(copied_from_id, copied_weeks)",
        "This shift was already copied to that week.",
    )

    def action_copy_previous_week(self):
        """From the timeline: the week before the one on the screen, with its filter."""
        context = self.env.context
        if context.get("pan_gantt_scale") != "week":
            raise UserError(self.env._("Show a week first."))
        copies = self._copy_week(
            fields.Date.to_date(context["pan_gantt_first_day"]),
            self._get_timeline_domain(context.get("pan_gantt_domain")),
        )
        if copies:
            message = self.env._("%s shifts copied.", len(copies))
        else:
            message = self.env._("Nothing to copy.")
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "success" if copies else "warning",
                "message": message,
                "next": {
                    "type": "ir.actions.act_window_close",
                    "infos": {"pan_gantt_highlight": copies.ids},
                },
            },
        }

    @api.model
    def _copy_week(self, first_day, domain=(), weeks=1):
        """Copy the shifts that start in the seven days that are ``weeks`` before ``first_day``, as drafts on the same
        day of the week at the same time on the clock.

        Left out are shifts of a repeat that itself comes to the new week, shifts that were copied there before, and one
        for every shift that is there already with the same person, role and times: a week that was copied in the Odoo
        it came from has no mark.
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
        done |= shifts.filtered(
            lambda shift: weeks in shift.sudo().whole_copy_ids.mapped("copied_weeks")
        )
        runs = defaultdict(bool)
        for repeat in shifts.sudo().repeat_id:
            tz = repeat.tz
            days = (
                fields.Datetime.to_datetime(day)
                for day in (first_day, first_day + timedelta(days=7))
            )
            runs[repeat.id] = repeat._runs_between(*(to_utc(day, tz) for day in days))
        there = Counter(
            other._get_copy_key(other.start, other.stop)
            for other in self.sudo().search(
                [
                    ("company_id", "in", shifts.company_id.ids),
                    ("start", ">=", midnight + timedelta(weeks=weeks, days=-1)),
                    ("start", "<", midnight + timedelta(weeks=weeks, days=8)),
                    # Of what this app copied is known what it stands for.
                    ("copied_weeks", "!=", weeks),
                ]
            )
        )
        vals_list = []
        for shift in shifts - done:
            if runs[shift.sudo().repeat_id.id]:
                continue
            tz = clocks[shift]
            start, stop = (
                to_utc(to_local(moment, tz) + timedelta(weeks=weeks), tz)
                for moment in (shift.start, shift.stop)
            )
            stop = max(stop, start + timedelta(minutes=1))
            key = shift._get_copy_key(start, stop)
            if there[key]:
                there[key] -= 1
                continue
            vals_list.append(
                {
                    **shift._get_copied_values(),
                    "start": start,
                    "stop": stop,
                    "copied_from_id": shift.id,
                    "copied_weeks": weeks,
                }
            )
        return self.create(vals_list)

    def _get_copy_key(self, start, stop):
        """What makes a shift the same as another one, to who plans."""
        self.ensure_one()
        return self.company_id.id, self.resource_id.id, self.role_id.id, start, stop

    def _pan_gantt_split(self, first, second):
        """The scissors of the timeline. The rest is a draft on its own, also of a repeat, at the same percentage of
        its own hours. Who was told about the whole keeps seeing that until the planner publishes."""
        self.ensure_one()
        values = {**self._get_copied_values(), **second}
        values["swap_requested"] = bool(values["resource_id"]) and self.swap_requested
        # First written, so that a copy that is made at the same moment is seen, or makes this start over.
        self.write(first)
        copies = self.sudo().search([("copied_from_id", "=", self.id)])
        copies |= self.sudo().whole_copy_ids
        return self.create({**values, "whole_copy_ids": [Command.set(copies.ids)]})
