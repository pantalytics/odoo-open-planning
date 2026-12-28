# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    pan_planning_months_ahead = fields.Integer(
        "Months Ahead", default=6, help="How far ahead repeated shifts are made."
    )
    pan_planning_open_all = fields.Boolean(
        "Everybody's Shifts",
        help="Employees see the published shifts of their colleagues too.",
    )
    pan_planning_change = fields.Selection(
        [
            ("no", "Nothing"),
            ("swap", "Ask to swap a shift"),
            ("give_back", "Give back a shift"),
        ],
        "Employees Can",
        default="no",
        required=True,
    )
    pan_planning_change_days = fields.Integer(
        "Days Before",
        default=2,
        help="Until how many days before the shift an employee can do so.",
    )
    pan_planning_links = fields.Boolean(
        "Schedule Links",
        help="Planners can share a schedule with somebody who has no login.",
    )
    pan_planning_link_days = fields.Integer(
        "Link Ends After", default=30, help="Days until a new link ends."
    )
    # Reading and acting are two things: a link is a secret in a mail, which others may read or forward.
    pan_planning_link_act = fields.Boolean(
        "Take and Swap with a Link",
        help="Who has a link can take, swap and give back shifts, as with a login.",
    )
    pan_planning_feed = fields.Boolean(
        "Calendar Feed",
        help="Employees can read their shifts in their own calendar app.",
    )

    _pan_planning_months_ahead_check = models.Constraint(
        "CHECK(pan_planning_months_ahead BETWEEN 1 AND 24)",
        "Choose 1 to 24 months ahead.",
    )
    _pan_planning_link_days_check = models.Constraint(
        "CHECK(pan_planning_link_days BETWEEN 1 AND 366)",
        "A link ends after 1 to 366 days.",
    )

    @api.model_create_multi
    def create(self, vals_list):
        companies = super().create(vals_list)
        if any(companies.mapped("pan_planning_open_all")):
            self.env.registry.clear_cache()
        return companies

    def write(self, vals):
        result = super().write(vals)
        if "pan_planning_open_all" in vals:
            # Whether the menu Everybody is there.
            self.env.registry.clear_cache()
        return result
