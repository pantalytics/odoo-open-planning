# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.addons.pan_planning.tools import PLANNER
from odoo.exceptions import ValidationError
from odoo.fields import Domain


class PlanningShift(models.Model):
    """A shift for a project, and a task in it. Employees see both, as they were sent."""

    _inherit = "pan.planning.shift"

    project_id = fields.Many2one(
        "project.project",
        "Project",
        compute="_compute_project_id",
        store=True,
        readonly=False,
        precompute=True,
        index="btree_not_null",
        ondelete="set null",
        domain="[('company_id', 'in', [company_id, False]), ('is_template', '=', False)]",
    )
    task_id = fields.Many2one(
        "project.task",
        "Task",
        compute="_compute_task_id",
        store=True,
        readonly=False,
        precompute=True,
        index="btree_not_null",
        ondelete="set null",
        domain="[('company_id', 'in', [company_id, False]), ('project_id', '!=', False), ('project_id', '=?', project_id)]",
    )
    template_id = fields.Many2one(
        domain="['|', ('role_id', '=', False), ('role_id', 'in', template_role_ids),"
        " '|', ('project_id', '=', False), '&', ('project_active', '=', True),"
        " ('project_company_id', 'in', [company_id, False])]",
    )
    sent_project_id = fields.Many2one(
        "project.project", copy=False, readonly=True, groups=PLANNER
    )
    sent_task_id = fields.Many2one(
        "project.task", copy=False, readonly=True, groups=PLANNER
    )

    @api.depends("task_id.project_id")
    def _compute_project_id(self):
        for shift in self:
            shift.project_id = shift.task_id.project_id or shift.project_id

    @api.depends("project_id")
    def _compute_task_id(self):
        for shift in self:
            if shift.task_id.project_id != shift.project_id:
                shift.task_id = False

    def _is_chosen(self, name, filled):
        # Who chose a task chose its project.
        return super()._is_chosen(name, filled) or (
            name == "project_id" and bool(self.task_id)
        )

    @api.model
    def _pan_gantt_rows(self, field_name, domain, start, stop):
        """Every open project has a row, to plan on."""
        Project = self.env["project.project"]
        if field_name != "project_id" or not Project.has_access("read"):
            return super()._pan_gantt_rows(field_name, domain, start, stop)
        projects = Project.search(
            self._get_row_domain("project_id", domain)
            & Domain("is_template", "=", False)
            & Domain("company_id", "in", [*self.env.companies.ids, False])
        )
        return [
            {"id": project.id, "name": project.display_name}
            for project in projects
            if not project.sudo().stage_id.fold
        ]

    @api.constrains("project_id", "task_id", "company_id")
    def _check_project_company(self):
        for shift in self.sudo():
            for record in (shift.project_id, shift.task_id):
                if record.company_id and record.company_id != shift.company_id:
                    raise ValidationError(
                        self.env._("%s is of another company.", record.display_name)
                    )

    @api.model
    def _get_copied_fields(self):
        return [*super()._get_copied_fields(), "project_id", "task_id"]

    @api.model
    def _get_told_fields(self):
        return {
            **super()._get_told_fields(),
            "project_id": "sent_project_id",
            "task_id": "sent_task_id",
        }

    @api.model
    def _get_mail_details(self, values):
        names = [values[name].sudo().name for name in ("project_id", "task_id")]
        return [*super()._get_mail_details(values), *filter(None, names)]
