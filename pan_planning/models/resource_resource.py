# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict
from datetime import datetime, time, timedelta

from odoo import api, fields, models
from odoo.tools.intervals import Intervals

from ..tools import aware, hours, naive


class ResourceResource(models.Model):
    _inherit = "resource.resource"

    pan_role_ids = fields.Many2many(
        "pan.planning.role",
        "pan_planning_role_resource_rel",
        "resource_id",
        "role_id",
        "Planning Roles",
    )
    pan_default_role_id = fields.Many2one(
        "pan.planning.role",
        "Default Planning Role",
        compute="_compute_pan_default_role_id",
        store=True,
        readonly=False,
        domain="[('id', 'in', pan_role_ids)]",
    )

    @api.depends("pan_role_ids")
    def _compute_pan_default_role_id(self):
        for resource in self:
            if resource.pan_default_role_id not in resource.pan_role_ids:
                resource.pan_default_role_id = resource.pan_role_ids[:1]

    @api.model
    def action_pan_new_employee(self):
        """A person to plan is an employee; making one needs the right to do so in Employees."""
        self.env["hr.employee"].check_access("create")
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("New Employee"),
            "res_model": "hr.employee",
            "views": [(False, "form")],
            "target": "current",
        }

    def write(self, vals):
        leaving = (
            self.filtered("active") if vals.get("active") is False else self.browse()
        )
        result = super().write(vals)
        if leaving:
            # What somebody who is gone still had to do is open again.
            shifts = self.env["pan.planning.shift"].sudo()
            # It is still what its repeat says: who takes over the repeat gets it too.
            shifts = shifts.with_context(pan_planning_generating=True)
            shifts.search(
                [
                    ("resource_id", "in", leaving.ids),
                    ("start", ">", fields.Datetime.now()),
                ]
            ).write(
                {
                    "resource_id": False,
                    "state": "draft",
                    "swap_requested": False,
                }
            )
        return result

    @api.ondelete(at_uninstall=False)
    def _unlink_pan_forget(self):
        """Nobody can be told any more that a shift went to somebody else."""
        shifts = self.env["pan.planning.shift"].sudo()
        shifts.search([("sent_resource_id", "in", self.ids)])._forget_sent()

    def _pan_get_leaves(self, start, stop):
        """Time off and closing days: ``{resource id: [(start, stop, reason)]}``, moments in UTC."""
        result = defaultdict(list)
        if not self:
            return result
        leaves = (
            self.env["resource.calendar.leaves"]
            .sudo()
            .search(
                [
                    ("date_from", "<", stop),
                    ("date_to", ">", start),
                    ("time_type", "=", "leave"),
                    ("resource_id", "in", [*self.ids, False]),
                ]
            )
        )
        for leave in leaves:
            if leave.resource_id:
                resources = leave.resource_id
            else:
                resources = self.filtered(
                    lambda resource, leave=leave: (
                        (
                            not leave.calendar_id
                            or leave.calendar_id == resource.calendar_id
                        )
                        and (
                            not leave.company_id
                            or leave.company_id == resource.company_id
                        )
                    )
                )
            reason = self._pan_get_leave_reason(leave)
            for resource in resources:
                result[resource.id].append((leave.date_from, leave.date_to, reason))
        return result

    @api.model
    def _pan_get_leave_reason(self, leave):
        """What a planner reads. Why somebody is away is theirs, so only the name of a day for everybody."""
        return (
            self.env._("Time Off")
            if leave.resource_id
            else leave.name or self.env._("Closed")
        )

    def _pan_get_work(self, start, stop):
        """Working hours by the calendar, without looking at time off, and the breaks in them.

        :return: two dicts of Intervals by resource id. Somebody with flexible hours or without a calendar has
            the whole period as working hours, and no breaks
        """
        # Who has no contract yet, or no more, has no working hours.
        work, breaks = defaultdict(Intervals), defaultdict(Intervals)
        start, stop = aware(start), aware(stop)
        resources = self.sudo()
        flexible = resources.filtered(lambda resource: resource._is_flexible())
        for resource in flexible:
            work[resource.id] = Intervals(
                [(start, stop, self.env["resource.calendar.attendance"])]
            )
        fixed = resources - flexible
        if fixed:
            work.update(
                fixed._get_valid_work_intervals(start, stop, compute_leaves=False)[0]
            )
            for calendar, group in fixed.grouped("calendar_id").items():
                breaks.update(
                    calendar._attendance_intervals_batch(
                        start, stop, resources=group, lunch=True
                    )
                )
        return work, breaks

    def _pan_get_capacity(self, start, stop, work, leaves):
        """The hours that fit in a period, by resource id; nothing for who has no calendar."""
        result = {}
        for resource in self.sudo().filtered("calendar_id"):
            off = Intervals(
                [(aware(a), aware(b), resource) for a, b, __ in leaves[resource.id]]
            )
            available = work[resource.id] - off
            total = sum(hours(b - a) for a, b, __ in available)
            if resource._is_flexible():
                total = total / 24 / 7 * resource.calendar_id.hours_per_week
            result[resource.id] = round(total, 2)
        return result

    def _pan_get_closed(self, start, stop, tz, work, leaves):
        """What the timeline draws as closed: ``{resource id: [(start, stop, reason)]}``.

        Of one day every hour outside the working hours. Of more days the half days nobody works, as nights and
        breaks would only be noise.
        """
        result = {}
        is_day = stop - start <= timedelta(days=1, hours=1)
        for resource in self:
            free = []
            if is_day:
                whole = Intervals([(aware(start), aware(stop), resource)])
                free = [
                    (naive(a), naive(b), False)
                    for a, b, __ in whole - work[resource.id]
                ]
            else:
                free = self._pan_get_free_halves(start, stop, tz, work[resource.id])
            result[resource.id] = [
                *free,
                *resource._pan_get_away(start, stop, tz, work, leaves[resource.id]),
            ]
        return result

    def _pan_get_away(self, start, stop, tz, work, leaves):
        """Leaves as the timeline of a period draws them. Of more days than one the half days in which nothing is left
        to work, as Odoo keeps a day off as 8:00 to 17:00."""
        self.ensure_one()
        if stop - start <= timedelta(days=1, hours=1):
            return leaves
        result = []
        for first, last, *rest in leaves:
            away = Intervals([(aware(first), aware(last), self)])
            free = self._pan_get_free_halves(
                max(start, first), min(stop, last), tz, work[self.id] - away
            )
            result += [(a, b, *rest) for a, b, __ in free]
        return result

    @api.model
    def _pan_get_free_halves(self, start, stop, tz, work):
        """Half days without work by the clock of ``tz``, the ones that touch taken together."""
        worked = set()
        for first, last, __ in work:
            first, last = (
                first.astimezone(tz).replace(tzinfo=None),
                last.astimezone(tz).replace(tzinfo=None),
            )
            day = first.date()
            while day <= last.date():
                midnight = datetime.combine(day, time.min)
                # An hour of lunch on the other side of noon does not make a half day of work.
                if first < midnight + timedelta(hours=11.5) and last > midnight:
                    worked.add((day, 0))
                if last > midnight + timedelta(
                    hours=13.5
                ) and first < midnight + timedelta(days=1):
                    worked.add((day, 1))
                day += timedelta(days=1)
        free = []
        day = aware(start).astimezone(tz).date()
        last_day = aware(stop - timedelta(seconds=1)).astimezone(tz).date()
        while day <= last_day:
            midnight = datetime.combine(day, time.min)
            for half in (0, 1):
                if (day, half) not in worked:
                    a = naive(tz.localize(midnight + timedelta(hours=12 * half)))
                    b = naive(tz.localize(midnight + timedelta(hours=12 * (half + 1))))
                    if free and free[-1][1] == a:
                        free[-1] = (free[-1][0], b, False)
                    else:
                        free.append((a, b, False))
            day += timedelta(days=1)
        return free
