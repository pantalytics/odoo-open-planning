# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from bisect import bisect
from collections import defaultdict
from datetime import datetime, time, timedelta

from odoo import api, fields, models
from odoo.fields import Domain

from ..tools import hours, naive, to_local, to_utc, week_start
from .shift import PLANNER

FLAGS = ("is_double_booked", "is_on_leave", "is_outside_hours", "is_over_contract")
# What is off by less than this is rounding.
TOLERANCE = 0.02


class PlanningShift(models.Model):
    """Conflicts are worked out when they are looked at, as they depend on other shifts, calendars and time off.

    They tell when somebody is away, so for who is not a planner there are none.
    """

    _inherit = "pan.planning.shift"

    is_double_booked = fields.Boolean(
        "Double Booked",
        compute="_compute_conflicts",
        search="_search_is_double_booked",
    )
    is_on_leave = fields.Boolean(
        "Time Off",
        compute="_compute_conflicts",
        search="_search_is_on_leave",
    )
    is_outside_hours = fields.Boolean(
        "Outside Working Hours",
        compute="_compute_conflicts",
        search="_search_is_outside_hours",
    )
    is_over_contract = fields.Boolean(
        "More Than the Contract",
        compute="_compute_conflicts",
        search="_search_is_over_contract",
    )
    has_conflict = fields.Boolean(
        "Conflict",
        compute="_compute_conflicts",
        search="_search_has_conflict",
    )
    conflict = fields.Char("Conflicts", compute="_compute_conflicts")

    @api.depends_context("uid", "allowed_company_ids")
    @api.depends(
        "start", "stop", "resource_id", "allocated_percentage", "allocated_hours"
    )
    def _compute_conflicts(self):
        found = self._get_conflicts() if self._sees_conflicts() else {}
        # Most shifts have none: fill those in one go, a month is thousands of them.
        for name in (*FLAGS, "has_conflict", "conflict"):
            self[name] = False
        for shift, flags in found.items():
            if not flags:
                continue
            for name in flags:
                shift[name] = True
            # Working at other hours than usual is worth seeing, but nothing is wrong with it.
            shift.has_conflict = any(name != "is_outside_hours" for name in flags)
            shift.conflict = ", ".join(flags[name] for name in FLAGS if name in flags)

    @api.model
    def _sees_conflicts(self):
        return self.env.user.has_group(PLANNER)

    def _get_conflicts(self):
        """``{shift: {flag: text}}`` for the shifts with a resource, in one pass over all of them."""
        shifts = self.filtered(
            lambda shift: (
                shift.resource_id
                and shift.start
                and shift.stop
                and shift.stop > shift.start
            )
        )
        if not shifts:
            return {}
        resources = shifts.resource_id._origin.sudo()
        days = [
            to_local(moment, "UTC")
            for moment in (min(shifts.mapped("start")), max(shifts.mapped("stop")))
        ]
        # Whole weeks, for the hours of a week, and a day around them for the time zones.
        start = datetime.combine(week_start(days[0].date()), time.min) - timedelta(
            days=1
        )
        stop = datetime.combine(week_start(days[1].date()), time.min) + timedelta(
            days=8
        )
        rows = defaultdict(list)
        for shift in shifts:
            rows[shift.resource_id._origin.id].append(
                (
                    shift.start,
                    shift.stop,
                    shift.allocated_percentage,
                    shift.allocated_hours,
                    shift,
                )
            )
        # The ones on the screen count as they are there now, the others as they are saved.
        others = self.sudo().search_fetch(
            [
                ("resource_id", "in", resources.ids),
                ("start", "<", stop),
                ("stop", ">", start),
                ("id", "not in", shifts._origin.ids),
            ],
            ["start", "stop", "allocated_percentage", "allocated_hours", "resource_id"],
        )
        for other in others:
            rows[other.resource_id.id].append(
                (
                    other.start,
                    other.stop,
                    other.allocated_percentage,
                    other.allocated_hours,
                    None,
                )
            )
        leaves = resources._pan_get_leaves(start, stop)
        work, breaks = resources._pan_get_work(start, stop)
        result = {shift: {} for shift in shifts}
        for resource in resources:
            planned = sorted(rows[resource.id], key=lambda row: row[:2])
            self._flag_double_booked(result, planned)
            self._flag_over_contract(result, planned, resource)
            usual = [
                (naive(a), naive(b))
                for a, b, __ in work[resource.id] | breaks[resource.id]
            ]
            for first, last, __, __, shift in planned:
                if shift is None:
                    continue
                reasons = {
                    reason
                    for a, b, reason in leaves[resource.id]
                    if a < last and b > first
                }
                if reasons:
                    result[shift]["is_on_leave"] = ", ".join(sorted(reasons))
                if not self._is_usual(first, last, usual):
                    result[shift]["is_outside_hours"] = self.env._(
                        "Outside Working Hours"
                    )
        return result

    def _flag_double_booked(self, result, planned):
        """More than 100% at one moment. ``planned`` is in order of start."""
        active = []
        for row in planned:
            active = [other for other in active if other[1] > row[0]] + [row]
            if sum(other[2] for other in active) > 100 + TOLERANCE:
                for *__, shift in active:
                    if shift is not None:
                        result[shift]["is_double_booked"] = self.env._("Double Booked")

    def _flag_over_contract(self, result, planned, resource):
        """More hours in a week, Monday to Sunday by the clock of the person, than the calendar has."""
        contract = resource.calendar_id.hours_per_week
        if resource.resource_type != "user" or not contract:
            return
        weeks, in_week = defaultdict(float), defaultdict(list)
        for first, last, __, amount, shift in planned:
            for week, part in self._get_weeks(first, last, resource.tz):
                weeks[week] += amount * part
                in_week[week].append(shift)
        for week, total in weeks.items():
            if total > contract + TOLERANCE:
                text = self.env._(
                    "%(planned)s of %(contract)s hours",
                    planned=round(total, 1),
                    contract=round(contract, 1),
                )
                for shift in in_week[week]:
                    if shift is not None:
                        result[shift]["is_over_contract"] = text

    def _get_weeks(self, first, last, tz):
        """The weeks a shift is in, with which part of it. One of a day or less belongs to the week it starts in."""
        week = week_start(to_local(first, tz).date())
        if last - first <= timedelta(days=1):
            return [(week, 1.0)]
        result = []
        while (monday := to_utc(datetime.combine(week, time.min), tz)) < last:
            sunday = to_utc(datetime.combine(week + timedelta(days=7), time.min), tz)
            result.append(
                (week, (min(last, sunday) - max(first, monday)) / (last - first))
            )
            week += timedelta(days=7)
        return result

    def _is_usual(self, first, last, usual):
        """Whether somebody works then by the calendar. In more than a day there are nights: some work is enough."""
        inside = 0
        for a, b in usual[max(bisect(usual, (first, first)) - 1, 0) :]:
            if a >= last:
                break
            inside += max(hours(min(b, last) - max(a, first)), 0)
        return (
            inside > 0
            if last - first > timedelta(days=1)
            else inside >= hours(last - first) - TOLERANCE
        )

    # ------------------------------------------------------------------------------------------------- search

    def _search_is_double_booked(self, operator, value):
        return self._search_conflicts("is_double_booked", operator, value)

    def _search_is_on_leave(self, operator, value):
        return self._search_conflicts("is_on_leave", operator, value)

    def _search_is_outside_hours(self, operator, value):
        return self._search_conflicts("is_outside_hours", operator, value)

    def _search_is_over_contract(self, operator, value):
        return self._search_conflicts("is_over_contract", operator, value)

    def _search_has_conflict(self, operator, value):
        return self._search_conflicts("has_conflict", operator, value)

    @api.model
    def _search_conflicts(self, name, operator, value):
        """In the period on the timeline; elsewhere from a month ago on, as older conflicts are no news."""
        if operator != "in":
            return NotImplemented
        if not self._sees_conflicts():
            return Domain.FALSE
        context = self.env.context
        period = Domain("start", ">", fields.Datetime.now() - timedelta(days=31))
        if context.get("pan_gantt_start"):
            period = Domain("stop", ">", context["pan_gantt_start"]) & Domain(
                "start", "<", context["pan_gantt_stop"]
            )
        shifts = self.sudo().search(
            period
            & Domain("resource_id", "!=", False)
            & Domain("company_id", "in", self.env.companies.ids)
        )
        ids = shifts.filtered(name).ids
        domain = Domain("id", "in", ids)
        return domain if True in value else ~domain
