# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class PlanningSchedule(models.Model):
    _inherit = "pan.planning.schedule"
    _depends = {
        "pan.planning.shift": [
            "project_id",
            "sent_project_id",
            "sent_task_id",
            "task_id",
        ],
        "pan.planning.cancelled": ["project_id", "task_id"],
    }

    project_id = fields.Many2one("project.project", "Project", readonly=True)
    task_id = fields.Many2one("project.task", "Task", readonly=True)
