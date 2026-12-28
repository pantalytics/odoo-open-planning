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
    # Who plans is offered the templates of a project also without a right on it, as shifts show its name too.
    project_active = fields.Boolean("Project Active", related="project_id.active")
    project_company_id = fields.Many2one(related="project_id.company_id")

    @api.depends_context("allowed_company_ids")
    @api.depends("project_id.name", "project_id.company_id")
    def _compute_name(self):
        return super()._compute_name()

    def _get_details(self):
        # Who plans reads the names of projects on the shifts too, but not those of another company.
        project = self.project_id.sudo()
        company = project.company_id
        is_shown = project and (not company or company in self.env.companies)
        return [*super()._get_details(), *([project.name] if is_shown else [])]

    @api.model
    def _get_shift_fields(self):
        return [*super()._get_shift_fields(), "project_id"]
