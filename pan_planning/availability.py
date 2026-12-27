# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Who can have another shift, for Auto Plan. What the conflicts of a shift tell afterwards is asked beforehand here."""

from collections import defaultdict
from datetime import datetime, time, timedelta
from functools import cached_property

from odoo.tools.intervals import Intervals

from .models.shift import _overlap
from .models.shift_conflict import TOLERANCE
from .tools import aware, hours, naive, to_local, to_utc, whole_weeks

# Why nobody gets a shift, from the first thing to look at to the last. The one that came furthest is told.
PAST, NO_ROLE, NOBODY, FLEXIBLE, OUTSIDE, OFF, BUSY, OVER = range(8)


def get_reasons(env):
    return {
        PAST: env._("Already Started"),
        NO_ROLE: env._("No Role"),
        NOBODY: env._("Nobody With This Role"),
        FLEXIBLE: env._("Flexible Hours"),
        OUTSIDE: env._("Outside Working Hours"),
        OFF: env._("Time Off"),
        BUSY: env._("Nobody Free"),
        OVER: env._("More Than the Contract"),
    }


def get_resources(env, roles, companies):
    """Everybody and everything with one of these roles."""
    return (
        env["resource.resource"]
        .sudo()
        .search(
            [
                ("pan_role_ids", "in", roles.ids),
                ("company_id", "in", [*companies.ids, False]),
            ],
            order="id",
        )
    )


class Availability:
    """The hours, days off and shifts of resources in a period, read once. A shift that is given to somebody is
    booked here, so that the next one counts with it."""

    def __init__(self, resources, start, stop):
        self.resources = resources.sudo()
        self.start, self.stop = whole_weeks(start, stop)
        self.shifts = self.resources.env["pan.planning.shift"].sudo()
        self.flexible = {
            resource.id for resource in self.resources if resource._is_flexible()
        }
        self.work, self.breaks = self.resources._pan_get_work(self.start, self.stop)
        self.leaves = self.resources._pan_get_leaves(self.start, self.stop)
        self.booked = defaultdict(list)
        self.weeks, self.total = defaultdict(float), defaultdict(float)
        self._usual, self._found = {}, {}
        for shift in self.shifts.search_fetch(
            [
                ("resource_id", "in", self.resources.ids),
                ("start", "<", self.stop),
                ("stop", ">", self.start),
            ],
            [
                "start",
                "stop",
                "allocated_percentage",
                "allocated_hours",
                "resource_id",
            ],
        ):
            self.book(
                shift.resource_id,
                shift.start,
                shift.stop,
                shift.allocated_percentage,
                shift.allocated_hours,
            )

    @cached_property
    def closed(self):
        """Days off that are not of one resource."""
        return self.resources._pan_get_leaves(self.start, self.stop, own=False)

    @cached_property
    def contracts(self):
        """When somebody works here at all, by resource id."""
        fixed = self.resources.filtered(lambda r: r.id not in self.flexible)
        periods = fixed._get_calendars_validity_within_period(
            aware(self.start), aware(self.stop)
        )
        return {
            id_: Intervals(row for period in calendars.values() for row in period)
            for id_, calendars in periods.items()
        }

    # ------------------------------------------------------------------------------------------------- who

    def with_role(self, role, company):
        key = (role.id, company.id)
        if key not in self._found:
            self._found[key] = self.resources.filtered(
                lambda resource: (
                    role in resource.pan_role_ids
                    and resource.company_id.id in (company.id, False)
                )
            )
        return self._found[key]

    def get_order(self, resource, role, week):
        """Who goes first: whose default role it is, then who has the least of their hours planned, that week and in
        all the weeks looked at. The same people and shifts always give the same schedule."""
        contract = resource.calendar_id.hours_per_week or 40
        return (
            resource.pan_default_role_id != role,
            round(self.weeks[resource.id, week] / contract, 4),
            round(self.total[resource.id] / contract, 4),
            resource.id,
        )

    def book(self, resource, start, stop, percentage, amount):
        self.booked[resource.id].append((start, stop, percentage))
        self.total[resource.id] += amount
        for week, part in self.get_weeks(resource, start, stop):
            self.weeks[resource.id, week] += amount * part

    def get_weeks(self, resource, start, stop):
        return self.shifts._get_weeks(start, stop, resource.tz)

    # ---------------------------------------------------------------------------------------- a given period

    def find(self, role, company, start, stop, percentage=100, count=1, exact=False):
        """Who can have a shift from ``start`` to ``stop``, booked at once.

        :param count: how many different ones are asked for
        :param exact: the period is what a customer has it for, so for a material closing days are part of it
        :return: who, and why not more of them (``None`` when there are enough)
        """
        if not role:
            return [], NO_ROLE
        candidates = sorted(
            self.with_role(role, company),
            key=lambda r: self.get_order(r, role, self.get_weeks(r, start, stop)[0][0]),
        )
        found, reason = [], NOBODY
        for resource in candidates:
            if len(found) == count:
                break
            amount = self.get_hours(resource, start, stop) * percentage / 100
            refusal = self._refuse(resource, start, stop, percentage, amount, exact)
            if refusal is None:
                self.book(resource, start, stop, percentage, amount)
                found.append(resource)
            else:
                reason = max(reason, refusal)
        return found, None if len(found) == count else reason

    def get_hours(self, resource, start, stop):
        """As the hours of a shift are worked out, see ``pan.planning.shift._get_full_hours``."""
        length, a, b = hours(stop - start), aware(start), aware(stop)
        if length > 24 and resource.id not in self.flexible:
            return _overlap(self.work[resource.id], a, b)
        off = _overlap(self.breaks[resource.id], a, b)
        return length - off if off < length else length

    def _refuse(self, resource, start, stop, percentage, amount, exact):
        is_material = resource.resource_type != "user"
        if resource.id in self.flexible:
            # Nothing says when somebody with flexible hours works. A thing without hours is always there.
            if not is_material:
                return FLEXIBLE
        elif not self._works(resource, start, stop):
            return OUTSIDE
        away = self.leaves[resource.id]
        if exact and is_material:
            away = [leave for leave in away if leave not in self.closed[resource.id]]
        if any(first < stop and last > start for first, last, __ in away):
            return OFF
        if self._is_busy(resource, start, stop, percentage):
            return BUSY
        contract = resource.calendar_id.hours_per_week
        if (
            not is_material
            and contract
            and any(
                self.weeks[resource.id, week] + amount * part > contract + TOLERANCE
                for week, part in self.get_weeks(resource, start, stop)
            )
        ):
            return OVER
        return None

    def _works(self, resource, start, stop):
        """In the working hours, and all of it in the contract."""
        id_ = resource.id
        if id_ not in self._usual:
            self._usual[id_] = [
                (naive(a), naive(b)) for a, b, __ in self.work[id_] | self.breaks[id_]
            ]
        if not self.shifts._is_usual(start, stop, self._usual[id_]):
            return False
        inside = _overlap(self.contracts.get(id_, ()), aware(start), aware(stop))
        return inside >= hours(stop - start) - TOLERANCE

    def _is_busy(self, resource, start, stop, percentage):
        """More than 100% at one moment, as a double booking is."""
        rows = [
            row for row in self.booked[resource.id] if row[0] < stop and row[1] > start
        ]
        return any(
            percentage + sum(row[2] for row in rows if row[0] <= moment < row[1])
            > 100 + TOLERANCE
            for moment in {start, *(max(row[0], start) for row in rows)}
        )

    # ------------------------------------------------------------------------------------- a number of hours

    def spread(self, role, company, first_day, last_day, amount):
        """Divide hours of work over free working days, one shift a day. One person does all of it when somebody can;
        what is left goes to the next.

        :return: ``[(resource, start, stop)]``, booked, and why there is not more (``None`` when all of it is there)
        """
        if not role:
            return [], NO_ROLE
        found, reason = [], NOBODY
        candidates = list(self.with_role(role, company))
        while amount > TOLERANCE and candidates:
            offers = []
            for resource in candidates:
                days, refusal = self._get_free_days(
                    resource, first_day, last_day, amount
                )
                reason = max(reason, refusal)
                if days:
                    done = sum(day[2] for day in days)
                    is_all = done >= amount - TOLERANCE
                    week = self.get_weeks(resource, *days[0][:2])[0][0]
                    is_other, *order = self.get_order(resource, role, week)
                    ready = days[-1][1].date() if is_all else -round(done, 2)
                    offers.append(
                        ((not is_all, is_other, ready, *order), resource, days)
                    )
            if not offers:
                break
            __, resource, days = min(offers, key=lambda offer: offer[0])
            for start, stop, part in days:
                self.book(resource, start, stop, 100, part)
                found.append((resource, start, stop))
                amount -= part
            candidates.remove(resource)
        return found, reason if amount > TOLERANCE else None

    def _get_free_days(self, resource, first_day, last_day, amount):
        """``[(start, stop, hours)]`` for as many of the hours as fit, and what is in the way of the rest."""
        id_, tz = resource.id, resource.tz
        is_material = resource.resource_type != "user"
        if id_ in self.flexible and not is_material:
            return [], FLEXIBLE
        first, last = (
            aware(to_utc(datetime.combine(day, time.min), tz))
            for day in (first_day, last_day + timedelta(days=1))
        )
        work, breaks = self._get_day_hours(resource, first, last)
        away, booked = (
            Intervals([(aware(row[0]), aware(row[1]), resource) for row in rows])
            for rows in (
                self.leaves[id_],
                (row for row in self.booked[id_] if row[2]),
            )
        )
        there = (work | breaks) - away
        chunks = defaultdict(list)
        for a, b in _split_days(there - booked):
            pieces = [(max(a, c), min(b, d)) for c, d, __ in work if c < b and d > a]
            if pieces:
                day = to_local(naive(pieces[0][0]), tz).date()
                chunks[day].append((sum(hours(d - c) for c, d in pieces), pieces))
        contract = None if is_material else resource.calendar_id.hours_per_week
        weeks = defaultdict(float)
        days, is_over = [], False
        for day in sorted(chunks):
            free, pieces = max(chunks[day], key=lambda chunk: chunk[0])
            week = day - timedelta(days=day.weekday())
            part = min(free, amount)
            if contract:
                left = contract - self.weeks[id_, week] - weeks[week]
                is_over |= left < part - TOLERANCE
                part = min(part, left)
            # Not a quarter of an hour here and there.
            if part < min(amount, 1) - TOLERANCE:
                continue
            days.append((naive(pieces[0][0]), _get_end(pieces, part), part))
            weeks[week] += part
            amount -= part
            if amount <= TOLERANCE:
                break
        if is_over:
            return days, OVER
        if not work:
            return days, OUTSIDE
        return days, BUSY if there else OFF

    def _get_day_hours(self, resource, first, last):
        """Working hours and breaks in a period. What has no hours of its own follows the company, or it would work
        day and night. It has no lunch."""
        whole = Intervals([(first, last, resource)])
        calendar = resource.company_id.resource_calendar_id
        if resource.id not in self.flexible:
            work, breaks = self.work[resource.id], self.breaks[resource.id]
        elif calendar and not calendar.flexible_hours:
            breaks = Intervals()
            work = calendar._attendance_intervals_batch(first, last)[False]
            work |= calendar._attendance_intervals_batch(first, last, lunch=True)[False]
        else:
            work = breaks = Intervals()
        return work & whole, breaks & whole


def _split_days(intervals):
    """What goes on day and night is not one shift."""
    for start, stop, __ in intervals:
        while stop - start > timedelta(days=1):
            yield start, start + timedelta(days=1)
            start += timedelta(days=1)
        yield start, stop


def _get_end(pieces, amount):
    """When so many hours of these pieces of work are done, on a whole minute."""
    left = timedelta(hours=amount)
    for start, stop in pieces:
        end = start + left
        if end <= stop + timedelta(minutes=1):
            end = naive(min(end, stop))
            rest = timedelta(seconds=end.second, microseconds=end.microsecond)
            return end + timedelta(minutes=1) - rest if rest else end
        left -= stop - start
    return naive(pieces[-1][1])
