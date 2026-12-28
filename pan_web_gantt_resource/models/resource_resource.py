# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import math
from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz

from odoo import api, models
from odoo.tools.intervals import Intervals

from ..tools import aware, hours, naive

# A year is too far away to draw days off in.
LONGEST = timedelta(days=62)
# How far ahead to look for the hours a piece of work needs.
AHEAD = (LONGEST, timedelta(days=366), timedelta(days=3 * 366))
# What is off by less than this is rounding.
TOLERANCE = 0.02


class ResourceResource(models.Model):
    """When somebody or something works, as a row of a timeline shows it."""

    _inherit = "resource.resource"

    def _pan_get_row_info(self, start, stop):
        """What ``_pan_gantt_row_info`` gives of these resources, by resource id: the hours that fit in the period, and
        what is closed. Nothing for a period in which a day is too small to see."""
        if not self or stop - start > LONGEST:
            return {}
        tz = pytz.timezone(self.env.user.tz or "UTC")
        work, __ = self._pan_get_work(start, stop)
        leaves = self._pan_get_leaves(start, stop)
        capacity = self._pan_get_capacity(start, stop, work, leaves)
        closed = self._pan_get_closed(start, stop, tz, work, leaves)
        result = {}
        for resource in self:
            result[resource.id] = {"unavailable": closed[resource.id]}
            if resource.id in capacity:
                result[resource.id]["capacity"] = capacity[resource.id]
        return result

    def _pan_get_leaves(self, start, stop, own=True):
        """Time off and closing days: ``{resource id: [(start, stop, reason)]}``, moments in UTC. Without ``own`` only
        the days that are not of one resource."""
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
                    ("resource_id", "in", [*(self.ids if own else []), False]),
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

    def _pan_get_times(self, start, stop):
        """When these resources work, days off left out: ``{resource id: [(start, stop)]}``, moments in UTC. Of who has
        flexible hours those of the company, as theirs are not on any day."""
        flexible = self.filtered(lambda resource: resource._is_flexible())
        work = (self - flexible)._pan_get_work(start, stop)[0]
        for resource in flexible:
            calendar = resource.company_id.resource_calendar_id
            if calendar and not calendar.flexible_hours:
                work[resource.id] = calendar._attendance_intervals_batch(
                    aware(start), aware(stop), tz=pytz.timezone(resource.tz or "UTC")
                )[False]
            else:
                work[resource.id] = Intervals()
        leaves = self._pan_get_leaves(start, stop)
        result = {}
        for resource in self:
            off = [(aware(a), aware(b), resource) for a, b, __ in leaves[resource.id]]
            times = work[resource.id] - Intervals(off)
            result[resource.id] = [(naive(a), naive(b)) for a, b, __ in times]
        return result

    def _pan_get_end(self, start, amount, whole_day=False):
        """The end of the working day on which this many hours are worked, days off left out, or False: for what fits in
        a day, for who has no working hours, and for what is not done in three years.

        :param whole_day: ``start`` stands for its day, and all hours of that day count
        """
        self.ensure_one()
        # Flexible hours are not on any day: those of the company then.
        calendar = (
            self.company_id.resource_calendar_id
            if self._is_flexible()
            else self.calendar_id
        )
        if not calendar or calendar.flexible_hours or not amount:
            return False
        if amount <= calendar.hours_per_day + TOLERANCE:
            return False
        tz = pytz.timezone(self.tz or "UTC")
        if whole_day:
            day = aware(start).astimezone(tz).date()
            start = naive(tz.localize(datetime.combine(day, time.min)))
        for ahead in AHEAD:
            stop = start + ahead
            if self._is_flexible():
                work = calendar._attendance_intervals_batch(
                    aware(start), aware(stop), tz=tz
                )[False]
            else:
                work = self._pan_get_work(start, stop)[0][self.id]
            leaves = self._pan_get_leaves(start, stop)[self.id]
            work -= Intervals([(aware(a), aware(b), self) for a, b, __ in leaves])
            days = {}
            for first, last, __ in work:
                day = first.astimezone(tz).date()
                total, __ = days.get(day, (0, None))
                days[day] = (total + hours(last - first), naive(last))
            done = 0
            for total, end in days.values():
                done += total
                if done >= amount - TOLERANCE:
                    return end
        return False

    def _pan_get_capacity(self, start, stop, work, leaves):
        """The hours that fit in a period, by resource id; nothing for who has no calendar."""
        result = {}
        for resource in self.sudo().filtered("calendar_id"):
            off = Intervals(
                [(aware(a), aware(b), resource) for a, b, __ in leaves[resource.id]]
            )
            if resource._is_flexible():
                total = resource._pan_get_flexible_capacity(start, stop, off)
            else:
                available = work[resource.id] - off
                total = sum(hours(b - a) for a, b, __ in available)
            result[resource.id] = round(total, 2)
        return result

    def _pan_get_flexible_capacity(self, start, stop, off):
        """The hours of the contract in a period, for who has no fixed ones: of a week as many days from Monday on as
        they need, so the same as a colleague with as many fixed hours. A day off takes the hours of a day."""
        self.ensure_one()
        tz = pytz.timezone(self.env.user.tz or "UTC")
        per_day, per_week = (
            self.calendar_id.hours_per_day,
            self.calendar_id.hours_per_week,
        )
        away = self._pan_get_hours_per_day(off, tz)
        if stop - start <= timedelta(days=1, hours=1):
            return max(per_day - sum(away.values()), 0)
        workdays = max(5, math.ceil(per_week / per_day)) if per_day else 0
        weeks = defaultdict(float)
        for day in self._pan_get_hours_per_day([(aware(start), aware(stop), self)], tz):
            week = day - timedelta(days=day.weekday())
            left = per_week - per_day * day.weekday()
            weeks[week] += max(min(per_day, left), 0)
            if day.weekday() < workdays:
                weeks[week] -= min(per_day, away.get(day, 0))
        return sum(max(total, 0) for total in weeks.values())

    def _pan_get_flexible_hours(self, start, stop):
        """The hours of a piece of work of more than a day, for who has no fixed ones: of every day at most a day of
        work, and of a week at most the contract."""
        self.ensure_one()
        tz = pytz.timezone(self.tz or "UTC")
        calendar = self.calendar_id
        weeks = defaultdict(float)
        days = self._pan_get_hours_per_day([(aware(start), aware(stop), self)], tz)
        for day, amount in days.items():
            week = day - timedelta(days=day.weekday())
            weeks[week] += min(amount, calendar.hours_per_day or 8)
        return sum(min(w, calendar.hours_per_week or w) for w in weeks.values())

    @api.model
    def _pan_get_hours_per_day(self, intervals, tz):
        """``{day: hours}`` of intervals, by the clock of ``tz``."""
        result = defaultdict(float)
        for first, last, __ in intervals:
            day = first.astimezone(tz).date()
            while first < last:
                day += timedelta(days=1)
                end = min(tz.localize(datetime.combine(day, time.min)), last)
                result[day - timedelta(days=1)] += hours(end - first)
                first = end
        return result

    def _pan_get_closed(self, start, stop, tz, work, leaves):
        """What the timeline draws as closed: ``{resource id: [(start, stop, reason)]}``.

        Of one day every hour outside the working hours. Of more days the half days nobody works, as nights and
        breaks would only be noise.
        """
        result, known = {}, {}
        is_day = stop - start <= timedelta(days=1, hours=1)
        for resource in self:
            if is_day:
                whole = Intervals([(aware(start), aware(stop), resource)])
                free = [
                    (naive(a), naive(b), False)
                    for a, b, __ in whole - work[resource.id]
                ]
            else:
                # Most people work the same hours.
                times = tuple((a, b) for a, b, __ in work[resource.id])
                if times not in known:
                    known[times] = self._pan_get_free_halves(
                        start, stop, tz, work[resource.id]
                    )
                free = known[times]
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
        if self.sudo()._is_flexible():
            work = {self.id: self._pan_get_middays(start, stop, tz)}
        result = []
        for first, last, *rest in leaves:
            away = Intervals([(aware(first), aware(last), self)])
            free = self._pan_get_free_halves(
                max(start, first), min(stop, last), tz, work[self.id] - away
            )
            result += [(a, b, *rest) for a, b, __ in free]
        return result

    def _pan_get_middays(self, start, stop, tz):
        """What a day off has to cover for who may work at any hour: Odoo keeps theirs as some hours around noon."""
        day, last = (aware(moment).astimezone(tz).date() for moment in (start, stop))
        middays = []
        while day <= last:
            middays.append(
                tuple(
                    tz.localize(datetime.combine(day, time(hour))) for hour in (10, 15)
                )
                + (self,)
            )
            day += timedelta(days=1)
        return Intervals(middays)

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
