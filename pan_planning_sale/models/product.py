# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    pan_is_planned = fields.Boolean(
        "Plan Shifts", help="What is sold of this service is planned in shifts."
    )
    pan_planning_role_id = fields.Many2one(
        "pan.planning.role", "Planning Role", ondelete="set null"
    )
