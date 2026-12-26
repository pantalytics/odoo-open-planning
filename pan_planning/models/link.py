# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import secrets
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import consteq


class PlanningLink(models.Model):
    """The schedule of one person, as it was sent, for who has the link. It shows, it does not change anything."""

    _name = "pan.planning.link"
    _description = "Schedule Link"
    _order = "date_end desc, id desc"

    resource_id = fields.Many2one(
        "resource.resource",
        "Employee",
        required=True,
        ondelete="cascade",
        index=True,
        domain="[('resource_type', '=', 'user')]",
    )
    company_id = fields.Many2one(
        "res.company",
        compute="_compute_company_id",
        store=True,
        required=True,
        precompute=True,
        index=True,
    )
    token = fields.Char(
        copy=False,
        readonly=True,
        default=lambda self: secrets.token_urlsafe(32),
        index=True,
    )
    date_end = fields.Date(
        "Ends On",
        required=True,
        default=lambda self: (
            fields.Date.context_today(self)
            + timedelta(days=self.env.company.pan_planning_link_days)
        ),
    )
    active = fields.Boolean(default=True)
    url = fields.Char("Link", compute="_compute_url")
    state = fields.Selection(
        [("open", "Open"), ("ended", "Ended")], compute="_compute_state"
    )

    @api.depends("resource_id")
    def _compute_company_id(self):
        for link in self:
            link.company_id = (
                link.resource_id.company_id or link.company_id or self.env.company
            )

    @api.depends("token")
    def _compute_url(self):
        for link in self:
            link.url = (
                f"{link.get_base_url()}/planning/{link.token}"
                if link.id and link.token
                else False
            )

    @api.depends(
        "date_end", "active", "company_id.pan_planning_links", "resource_id.active"
    )
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for link in self:
            is_open = link.active and link.date_end and link.date_end >= today
            is_open = (
                is_open
                and link.company_id.pan_planning_links
                and link.resource_id.active
            )
            link.state = "open" if is_open else "ended"

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.pop("token", None)
        links = super().create(vals_list)
        if not all(links.company_id.mapped("pan_planning_links")):
            raise UserError(self.env._("Schedule links are off in the settings."))
        return links

    def write(self, vals):
        if "token" in vals or "resource_id" in vals:
            raise UserError(self.env._("Make a new link instead."))
        return super().write(vals)

    def action_withdraw(self):
        self.active = False

    @api.model
    def _get_by_token(self, token):
        """The open link of a token, or nothing; the caller cannot tell a wrong one from one that ended."""
        link = (
            self.sudo().search([("token", "=", token)], limit=1)
            if token
            else self.browse()
        )
        return (
            link
            if link and consteq(link.token, token) and link.state == "open"
            else self.browse()
        )

    def _get_shifts(self):
        self.ensure_one()
        now = fields.Datetime.now()
        return self.env["pan.planning.schedule"].search(
            [
                ("resource_id", "=", self.resource_id.id),
                ("company_id", "=", self.company_id.id),
                ("stop", ">", now - timedelta(days=1)),
                ("start", "<", now + timedelta(days=92)),
            ],
            order="start, id",
        )
