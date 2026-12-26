# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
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

    @api.depends("product_id", "product_uom_id", "product_uom_qty", "state")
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
            is_open = line.state == "sale" and line.product_id.pan_is_planned
            line.pan_to_plan_hours = (
                max(line.pan_sold_hours - line.pan_planned_hours, 0.0)
                if is_open
                else 0.0
            )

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
            },
        }


class SaleOrder(models.Model):
    _inherit = "sale.order"

    pan_sold_hours = fields.Float("Sold Hours", compute="_compute_pan_hours")
    pan_planned_hours = fields.Float("Planned Hours", compute="_compute_pan_hours")

    @api.depends("order_line.pan_sold_hours", "order_line.pan_planned_hours")
    def _compute_pan_hours(self):
        for order in self:
            order.pan_sold_hours = sum(order.order_line.mapped("pan_sold_hours"))
            order.pan_planned_hours = sum(order.order_line.mapped("pan_planned_hours"))

    def action_pan_shifts(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "pan_planning.action_shift_list"
        )
        return {
            **action,
            "domain": [("sale_order_id", "=", self.id)],
            "context": {},
        }
