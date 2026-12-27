# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models


class PlanningTemplate(models.Model):
    _inherit = "pan.planning.template"

    project_id = fields.Many2one(
        "project.project",
        "Project",
        index="btree_not_null",
        ondelete="set null",
        domain="[('is_template', '=', False)]",
    )

    @api.depends("project_id.name")
    def _compute_name(self):
        return super()._compute_name()

    def _get_details(self):
        # Who plans reads the names of projects on the shifts too.
        name = self.project_id.sudo().name
        return [*super()._get_details(), *([name] if name else [])]

    @api.model
    def _get_shift_fields(self):
        return [*super()._get_shift_fields(), "project_id"]
