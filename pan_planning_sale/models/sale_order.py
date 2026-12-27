# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz

from odoo import api, fields, models
from odoo.addons.pan_planning.tools import naive, to_local, to_utc
from odoo.fields import Domain


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    pan_sold_hours = fields.Float(
        "Sold Hours", compute="_compute_pan_hours", compute_sudo=True
    )
    pan_planned_hours = fields.Float(
        "Planned Hours", compute="_compute_pan_hours", compute_sudo=True
    )
    pan_to_plan_hours = fields.Float(
        "To Plan",
        compute="_compute_pan_hours",
        compute_sudo=True,
        search="_search_pan_to_plan_hours",
    )

    @api.depends(
        "product_id", "product_uom_id", "product_uom_qty", "qty_delivered", "state"
    )
    def _compute_pan_hours(self):
        rows = self.env["pan.planning.shift"]._read_group(
            [("sale_line_id", "in", self.ids)],
            ["sale_line_id"],
            ["allocated_hours:sum"],
        )
        planned = {line.id: total for line, total in rows}
        for line in self:
            line.pan_sold_hours = line._get_pan_sold_hours()
            line.pan_planned_hours = planned.get(line._origin.id, 0.0)
            # What was delivered without a shift needs none any more, such as orders from before Planning.
            is_open = (
                line.state == "sale"
                and line.product_id.pan_is_planned
                and line.qty_delivered < line.product_uom_qty
            )
            left = line.pan_sold_hours - line.pan_planned_hours
            # Less than a minute is rounding, as 2 hours and 20 minutes are 2.33.
            line.pan_to_plan_hours = left if is_open and left > 0.02 else 0.0

    def _get_pan_sold_hours(self):
        """A unit is an hour, as in Odoo's own timesheets. What is not sold by time has no hours."""
        self.ensure_one()
        if not self.product_id.pan_is_planned:
            return 0.0
        hour = self.env.ref("uom.product_uom_hour")
        if self.product_uom_id == self.env.ref("uom.product_uom_unit"):
            return self.product_uom_qty
        if not self.product_uom_id._has_common_reference(hour):
            return 0.0
        return self.product_uom_id._compute_quantity(
            self.product_uom_qty, hour, round=False
        )

    @api.model
    def _search_pan_to_plan_hours(self, operator, value):
        """Worked out for the services of confirmed orders that are planned; the rest has nothing to plan."""
        if operator in Domain.NEGATIVE_OPERATORS:
            return NotImplemented
        lines = self.sudo().search(
            [("state", "=", "sale"), ("product_id.pan_is_planned", "=", True)]
        )
        field = self._fields["pan_to_plan_hours"]
        matches = field.filter_function(lines, "pan_to_plan_hours", operator, value)
        domain = Domain("id", "in", lines.filtered(matches).ids)
        if matches(self.new({})):
            domain |= Domain("id", "not in", lines.ids)
        return domain

    def action_pan_plan(self):
        """A shift for what is still to be planned."""
        self.ensure_one()
        start, stop = self._get_pan_times()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Plan"),
            "res_model": "pan.planning.shift",
            "views": [(False, "form")],
            "target": "new",
            "context": {
                "default_sale_line_id": self.id,
                "default_company_id": self.company_id.id,
                "default_role_id": self.product_id.pan_planning_role_id.id,
                "default_start": start,
                "default_stop": stop,
            },
        }

    def _get_pan_first_day(self):
        """The delivery date of the order when that is still to come, else tomorrow; and whether it is the first."""
        self.ensure_one()
        tz = self.company_id.sudo().resource_calendar_id.tz or self.env.user.tz or "UTC"
        today = to_local(fields.Datetime.now(), tz).date()
        delivery = self.order_id.commitment_date
        delivery = delivery and to_local(delivery, tz).date()
        if delivery and delivery > today:
            return delivery, True
        return today + timedelta(days=1), False

    def _get_pan_times(self):
        """When to plan it, to begin with: on the delivery date of the order when that is still to come, else on the
        next working day of the company, for as many working hours as there are to plan."""
        self.ensure_one()
        calendar = self.company_id.sudo().resource_calendar_id
        tz = calendar.tz or self.env.user.tz or "UTC"
        day, delivery = self._get_pan_first_day()
        amount = self.pan_to_plan_hours or self.pan_sold_hours or 8
        midnight = pytz.timezone(tz).localize(datetime.combine(day, time.min))
        work = []
        if calendar and not calendar.flexible_hours:
            days = timedelta(days=1 if delivery else 60)
            work = calendar._work_intervals_batch(midnight, midnight + days)[False]
        for first, __, __ in work:
            last = calendar.plan_hours(amount, first)
            if last:
                last = min(last, first + timedelta(days=365))
                return naive(first), naive(last).replace(microsecond=0)
        # A day nobody works, or no working hours at all.
        start = datetime.combine(day, time(9))
        return to_utc(start, tz), to_utc(start + timedelta(hours=min(amount, 8)), tz)


class SaleOrder(models.Model):
    _inherit = "sale.order"

    pan_sold_hours = fields.Float("Sold Hours", compute="_compute_pan_hours")
    pan_planned_hours = fields.Float("Planned Hours", compute="_compute_pan_hours")

    @api.depends("order_line.pan_sold_hours", "order_line.pan_planned_hours")
    def _compute_pan_hours(self):
        for order in self:
            order.pan_sold_hours = sum(order.order_line.mapped("pan_sold_hours"))
            order.pan_planned_hours = sum(order.order_line.mapped("pan_planned_hours"))

    def _action_cancel(self):
        """The shifts stay: whether somebody still goes is for the planner, who has to hear of it."""
        result = super()._action_cancel()
        self._pan_tell_planners()
        return result

    def _pan_tell_planners(self):
        shifts = (
            self.env["pan.planning.shift"]
            .sudo()
            .search(
                [
                    ("sale_order_id", "in", self.ids),
                    ("stop", ">", fields.Datetime.now()),
                ]
            )
        )
        told = defaultdict(shifts.browse)
        for shift in shifts:
            for user in shift._get_planners():
                told[shift.sale_order_id, user] |= shift
        for (order, user), mine in told.items():
            env = self.with_context(lang=user.lang).env
            text = env._(
                "%(order)s is cancelled, shifts still planned: %(count)s",
                order=order.name,
                count=len(mine),
            )
            mine[0]._notify_planner(user, text)

    def action_pan_shifts(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "pan_planning.action_shift_list"
        )
        return {
            **action,
            "domain": [("sale_order_id", "=", self.id)],
            "context": {"default_sale_order_id": self.id},
        }
