# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    pan_planning_months_ahead = fields.Integer(
        related="company_id.pan_planning_months_ahead", readonly=False
    )
    pan_planning_open_all = fields.Boolean(
        related="company_id.pan_planning_open_all", readonly=False
    )
    pan_planning_change = fields.Selection(
        related="company_id.pan_planning_change", readonly=False, required=True
    )
    pan_planning_change_days = fields.Integer(
        related="company_id.pan_planning_change_days", readonly=False
    )
    pan_planning_links = fields.Boolean(
        related="company_id.pan_planning_links", readonly=False
    )
    pan_planning_link_days = fields.Integer(
        related="company_id.pan_planning_link_days", readonly=False
    )
    pan_planning_link_act = fields.Boolean(
        related="company_id.pan_planning_link_act", readonly=False
    )
    pan_planning_feed = fields.Boolean(
        related="company_id.pan_planning_feed", readonly=False
    )
