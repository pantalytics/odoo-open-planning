# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import ValidationError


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
