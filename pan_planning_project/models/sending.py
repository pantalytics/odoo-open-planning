# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class PlanningCancelled(models.Model):
    _inherit = "pan.planning.cancelled"

    project_id = fields.Many2one("project.project", ondelete="set null")
    task_id = fields.Many2one("project.task", ondelete="set null")
