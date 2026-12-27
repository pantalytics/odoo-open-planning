# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain


class PlanningShift(models.Model):
    """A shift for a service that was sold. For planners; employees do not see for which order it is."""

    _inherit = "pan.planning.shift"

    sale_line_id = fields.Many2one(
        "sale.order.line",
        "Order Line",
        index="btree_not_null",
        ondelete="set null",
        domain="[('state', '=', 'sale'), ('product_id.pan_is_planned', '=', True), ('company_id', '=', company_id)]",
    )
    sale_order_id = fields.Many2one(
        related="sale_line_id.order_id", store=True, index="btree_not_null"
    )

    @api.model
    def default_get(self, field_names):
        """A new shift on the row of an order is for what is still to be planned of it."""
        values = super().default_get(field_names)
        # The order follows from its line.
        values.pop("sale_order_id", None)
        order = self.env["sale.order"].browse(
            self.env.context.get("default_sale_order_id") or []
        )
        if order and "sale_line_id" in field_names and not values.get("sale_line_id"):
            lines = order.order_line.filtered("product_id.pan_is_planned")
            line = lines.filtered("pan_to_plan_hours")[:1] or lines[:1]
            role = line.product_id.pan_planning_role_id
            values["sale_line_id"] = line.id
            if line:
                values["company_id"] = line.company_id.id
            if role and not values.get("role_id"):
                values["role_id"] = role.id
        return values

    @api.model
    def _pan_gantt_rows(self, field_name, domain, start, stop):
        """An order with something to plan has a row, before there is a shift for it."""
        Order = self.env["sale.order"]
        if field_name != "sale_order_id" or not Order.has_access("read"):
            return super()._pan_gantt_rows(field_name, domain, start, stop)
        lines = Domain("pan_to_plan_hours", ">", 0)
        orders = Order.search(
            self._get_row_domain("sale_order_id", domain)
            & Domain("company_id", "in", self.env.companies.ids)
            & Domain("order_line", "any", lines)
        )
        return [{"id": order.id, "name": order.display_name} for order in orders]

    @api.model
    def _get_copied_fields(self):
        return [*super()._get_copied_fields(), "sale_line_id"]

    @api.constrains("sale_line_id", "company_id")
    def _check_sale_company(self):
        for shift in self.sudo():
            if shift.sale_line_id and shift.sale_line_id.company_id != shift.company_id:
                raise ValidationError(
                    self.env._(
                        "%s is of another company.", shift.sale_order_id.display_name
                    )
                )
