# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import Counter
from datetime import timedelta
from math import ceil

from odoo import api, fields, models
from odoo.addons.pan_planning.availability import (
    NO_ROLE,
    Availability,
    get_reasons,
    get_resources,
)
from odoo.addons.pan_planning.tools import take_turns
from odoo.fields import Domain

# How far after its first day the hours of an order are planned.
HORIZON = timedelta(days=90)
# Order lines that start this close together are worked out with the same calendars and shifts.
TOGETHER = timedelta(days=31)


class SaleOrderLine(models.Model):
    """Auto Plan: draft shifts for what was sold, to who has the role of the product."""

    _inherit = "sale.order.line"

    def action_pan_auto_plan(self):
        self.env["pan.planning.shift"].check_access("create")
        self.check_access("read")
        return self._pan_auto_plan_action(self._pan_auto_plan())

    @api.model
    def _pan_auto_plan_action(self, result):
        """The message of Auto Plan on the timeline, for what was planned of these lines."""
        shifts = self.env["pan.planning.shift"]
        return shifts._get_auto_plan_action(
            {
                "given": shifts,
                "single": shifts,
                "made": result["shifts"],
                "notes": self._pan_get_left_notes(result["left"]),
            }
        )

    @api.model
    def _pan_get_left_notes(self, left):
        if not left:
            return []
        reasons = Counter(reason for __, reason in left.values())
        no_role = get_reasons(self.env)[NO_ROLE]
        # The role is missing on the product, so say which.
        products = {
            line.product_id.display_name
            for line, (__, reason) in left.items()
            if reason == no_role
        }
        return [
            self.env._(
                "Order lines left: %(count)s (%(reasons)s).",
                count=len(left),
                reasons=", ".join(
                    f"{reason}: {', '.join(sorted(products)) if reason == no_role else count}"
                    for reason, count in reasons.most_common()
                ),
            )
        ]

    def _pan_auto_plan(self, start=None, stop=None, units=None, among=None):
        """Make draft shifts for these lines, each for somebody who has the role of the product and is free.

        Without a period: for the hours that are still to be planned, from the delivery date or the next working day
        on, a shift per working day.

        With ``start`` and ``stop`` (UTC): exactly that period, as for something that is rented. Every unit gets a
        resource of its own, less what the line has shifts for already; what is sold by the hour or day is one unit.
        Calling it again makes no doubles, and shifts that a planner split are still one unit.

        :param units: with a period, how many resources each line has to have, instead of its quantity
        :param among: with a period, ``{line: resources}``: the only ones that may be chosen for that line
        :return: ``{"shifts": the new shifts, "left": {line: (amount, reason)}}``. ``left`` is empty when everything
            fitted. Its amount is in hours, with a period in units; its reason is text for the user. Nothing is made
            for what did not fit
        """
        self.env["pan.planning.shift"].check_access("create")
        lines = self._pan_claim()
        if start and stop:
            return lines._pan_plan_period(start, stop, units, among or {})
        return lines._pan_plan_hours(
            {line: line._get_pan_first_day()[0] for line in lines}
        )

    def _pan_claim(self):
        """What can be planned of these lines. The same button in another tab waits here, and then finds nothing left."""
        lines = self.exists()
        take_turns(lines)
        lines.invalidate_recordset(["pan_planned_hours", "pan_to_plan_hours"])
        return lines.filtered(
            lambda line: line.state == "sale" and line.product_id.pan_is_planned
        )

    def _pan_get_availability(self, start, stop):
        resources = get_resources(
            self.env, self.product_id.sudo().pan_planning_role_id, self.company_id
        )
        take_turns(resources)
        return Availability(resources, start, stop)

    def _pan_make_shifts(self, rows):
        """:param rows: ``(line, resource, start, stop)``"""
        shifts = self.env["pan.planning.shift"].create(
            [
                {
                    "sale_line_id": line.id,
                    "company_id": line.company_id.id,
                    "role_id": line.product_id.sudo().pan_planning_role_id.id,
                    "resource_id": resource.id,
                    "start": start,
                    "stop": stop,
                }
                for line, resource, start, stop in rows
            ]
        )
        self.invalidate_recordset(["pan_planned_hours", "pan_to_plan_hours"])
        self.order_id.invalidate_recordset(["pan_planned_hours", "pan_to_plan_hours"])
        return shifts

    def _pan_plan_period(self, start, stop, units, among):
        reasons = get_reasons(self.env)
        availability = self._pan_get_availability(start, stop)
        there = {
            line: len(shifts._pan_get_tracks())
            for line, shifts in self.env["pan.planning.shift"]
            .sudo()
            ._read_group(
                [("sale_line_id", "in", self.ids)], ["sale_line_id"], ["id:recordset"]
            )
        }
        rows, left = [], {}
        for line in self:
            count = line._pan_get_units() if units is None else units
            count -= there.get(line, 0)
            if count <= 0:
                continue
            found, reason = availability.find(
                line.product_id.sudo().pan_planning_role_id,
                line.company_id,
                start,
                stop,
                count=count,
                exact=True,
                among=among.get(line),
            )
            rows += [(line, resource, start, stop) for resource in found]
            if reason is not None:
                left[line] = (count - len(found), reasons[reason])
        return {"shifts": self._pan_make_shifts(rows), "left": left}

    def _pan_get_units(self):
        """How many resources a line has for a period: three rooms are three, eight hours are of one person."""
        self.ensure_one()
        hour = self.env.ref("uom.product_uom_hour")
        unit = self.env.ref("uom.product_uom_unit")
        if self.product_uom_id != unit and self.product_uom_id._has_common_reference(
            hour
        ):
            return 1 if self.product_uom_qty > 0 else 0
        return ceil(round(self.product_uom_qty, 2))

    def _pan_plan_hours(self, days, until=None):
        """:param days: ``{line: the first day to plan it on}``
        :param until: the last day, when that is sooner than the horizon
        """
        shifts, left = self.env["pan.planning.shift"], {}
        reasons = get_reasons(self.env)
        waiting = self.filtered(lambda line: line.pan_to_plan_hours > 0).sorted(
            lambda line: (days[line], line.order_id.id, line.sequence, line.id)
        )
        while waiting:
            first = days[waiting[0]]
            group = waiting.filtered(
                lambda line, first=first: days[line] <= first + TOGETHER
            )
            waiting -= group
            ends = {
                line: min(days[line] + HORIZON, until or days[line] + HORIZON)
                for line in group
            }
            availability = group._pan_get_availability(
                fields.Datetime.to_datetime(first),
                fields.Datetime.to_datetime(max(ends.values())),
            )
            rows = []
            for line in group:
                amount = line.pan_to_plan_hours
                found, reason = availability.spread(
                    line.product_id.sudo().pan_planning_role_id,
                    line.company_id,
                    days[line],
                    ends[line],
                    amount,
                )
                rows += [(line, *shift) for shift in found]
                if reason is not None:
                    left[line] = reasons[reason]
            shifts |= group._pan_make_shifts(rows)
        return {
            "shifts": shifts,
            "left": {
                line: (line.pan_to_plan_hours, text) for line, text in left.items()
            },
        }


class SaleOrder(models.Model):
    _inherit = "sale.order"

    pan_to_plan_hours = fields.Float("To Plan", compute="_compute_pan_to_plan_hours")

    @api.depends("order_line.pan_to_plan_hours")
    def _compute_pan_to_plan_hours(self):
        for order in self:
            order.pan_to_plan_hours = sum(order.order_line.mapped("pan_to_plan_hours"))

    def action_pan_auto_plan(self):
        self.check_access("read")
        return self.order_line.action_pan_auto_plan()

    def _pan_auto_plan(self, start=None, stop=None, units=None, among=None):
        """The same for the lines of these orders, see ``sale.order.line._pan_auto_plan``."""
        return self.order_line._pan_auto_plan(start, stop, units, among)


class PlanningShift(models.Model):
    _inherit = "pan.planning.shift"

    @api.model
    def _auto_plan_period(self, start, stop, domain):
        """Then also what was sold and has to be done in the period on the screen."""
        result = super()._auto_plan_period(start, stop, domain)
        lines = self.env["sale.order.line"]
        # Who does not see the orders has no To Plan either.
        if not start or not stop or not lines.has_access("read"):
            return result
        first, last = (
            fields.Datetime.context_timestamp(self, moment).date()
            for moment in (start, stop - timedelta(seconds=1))
        )
        days = {}
        for line in lines.search(
            [
                ("pan_to_plan_hours", ">", 0),
                ("company_id", "in", self.env.companies.ids),
            ]
        ):
            day, is_delivery = line._get_pan_first_day()
            # Without a date any week will do, and this is the one the planner is working on.
            day = day if is_delivery else max(day, first)
            if first <= day <= last and self._pan_is_on_screen(line, domain):
                days[line] = day
        if days:
            claimed = lines.union(*days)._pan_claim()
            planned = claimed._pan_plan_hours(days, until=last)
            result["made"] |= planned["shifts"]
            result["notes"] += lines._pan_get_left_notes(planned["left"])
        return result

    @api.model
    def _pan_is_on_screen(self, line, domain):
        """Whether an open shift for this line would be there, with the filter of the timeline."""
        if domain.is_true():
            return True
        shift = self.new(
            {
                "sale_line_id": line.id,
                "company_id": line.company_id.id,
                "role_id": line.product_id.pan_planning_role_id.id,
            }
        )
        return bool(shift.filtered_domain(Domain(domain)))
