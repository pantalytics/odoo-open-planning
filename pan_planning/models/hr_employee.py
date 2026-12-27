# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    pan_role_ids = fields.Many2many(
        related="resource_id.pan_role_ids", readonly=False, groups="hr.group_hr_user"
    )
    pan_default_role_id = fields.Many2one(
        related="resource_id.pan_default_role_id",
        readonly=False,
        groups="hr.group_hr_user",
    )

    def action_pan_planning(self):
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "pan_planning.action_shift_planner"
        )
        # Of this person only: without the first, open shifts are there too.
        action["domain"] = [
            ("resource_id", "!=", False),
            ("resource_id", "in", self.resource_id.ids),
        ]
        return action
