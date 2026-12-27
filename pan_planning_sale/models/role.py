# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class PlanningRole(models.Model):
    _inherit = "pan.planning.role"

    service_ids = fields.Many2many(
        "product.template",
        string="Services",
        compute="_compute_service_ids",
        inverse="_inverse_service_ids",
        domain="[('type', '=', 'service'), ('sale_ok', '=', True)]",
        help="What is sold of these services is planned in shifts of this role.",
    )

    def _compute_service_ids(self):
        services = self.env["product.template"].search(
            [("pan_planning_role_id", "in", self.ids), ("pan_is_planned", "=", True)]
        )
        for role in self:
            role.service_ids = services.filtered(
                lambda service, role=role: service.pan_planning_role_id == role._origin
            )

    def _inverse_service_ids(self):
        """The role is on the product. Who sets up roles may say so here without rights on products; it is all that is
        written of one."""
        for role in self:
            chosen = role.service_ids
            chosen.check_access("read")
            before = self.env["product.template"].search(
                [("pan_planning_role_id", "=", role.id), ("pan_is_planned", "=", True)]
            )
            (chosen - before).sudo().write(
                {"pan_planning_role_id": role.id, "pan_is_planned": True}
            )
            (before - chosen).sudo().write({"pan_planning_role_id": False})
