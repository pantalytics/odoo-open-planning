# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models
from odoo.addons.pan_planning.tools import PLANNER

# Hours of drafts count too, and employees do not see those: a task has often one person on it.
SEES_PLANNED = f"{PLANNER},hr_timesheet.group_hr_timesheet_approver"


class ProjectTask(models.Model):
    _inherit = "project.task"

    pan_planned_hours = fields.Float(
        "Planned Hours",
        compute="_compute_pan_planned_hours",
        compute_sudo=True,
        groups=SEES_PLANNED,
    )

    def _compute_pan_planned_hours(self):
        rows = self.env["pan.planning.shift"]._read_group(
            [("task_id", "in", self.ids)], ["task_id"], ["allocated_hours:sum"]
        )
        hours = {task.id: total for task, total in rows}
        for task in self:
            task.pan_planned_hours = hours.get(task._origin.id, 0.0)

    def action_pan_shifts(self):
        self.ensure_one()
        return {
            **self.project_id._pan_get_shifts_action([("task_id", "=", self.id)]),
            "context": {
                "default_project_id": self.project_id.id,
                "default_task_id": self.id,
            },
        }


class ProjectProject(models.Model):
    _inherit = "project.project"

    pan_planned_hours = fields.Float(
        "Planned Hours",
        compute="_compute_pan_planned_hours",
        compute_sudo=True,
        groups=SEES_PLANNED,
    )

    def _compute_pan_planned_hours(self):
        rows = self.env["pan.planning.shift"]._read_group(
            [("project_id", "in", self.ids)], ["project_id"], ["allocated_hours:sum"]
        )
        hours = {project.id: total for project, total in rows}
        for project in self:
            project.pan_planned_hours = hours.get(project._origin.id, 0.0)

    def action_pan_shifts(self):
        self.ensure_one()
        return {
            **self._pan_get_shifts_action([("project_id", "=", self.id)]),
            "context": {"default_project_id": self.id},
        }

    def _pan_get_shifts_action(self, domain):
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "pan_planning.action_shift_list"
        )
        return {**action, "domain": domain}
