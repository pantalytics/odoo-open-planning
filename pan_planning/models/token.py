# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re
import secrets
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import consteq


class PlanningToken(models.AbstractModel):
    """An address with a secret in it, that shows the schedule of one person in one company to who has it."""

    _name = "pan.planning.token"
    _description = "Secret Address of a Schedule"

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
    url = fields.Char("Link", compute="_compute_url")

    @api.depends("resource_id")
    def _compute_company_id(self):
        for record in self:
            record.company_id = (
                record.resource_id.company_id or record.company_id or self.env.company
            )

    @api.depends("token")
    def _compute_url(self):
        for record in self:
            record.url = (
                record.get_base_url() + record._get_path()
                if record.id and record.token
                else False
            )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.pop("token", None)
        return super().create(vals_list)

    def write(self, vals):
        if "token" in vals or "resource_id" in vals:
            raise UserError(self.env._("Make a new link instead."))
        return super().write(vals)

    def _get_path(self):
        raise NotImplementedError

    def _is_open(self):
        raise NotImplementedError

    @api.model
    def _get_by_token(self, token):
        """The open one of a token, or nothing; the caller cannot tell a wrong one from one that ended."""
        nothing = self.sudo().browse()
        if not re.fullmatch(r"[A-Za-z0-9_-]{40,60}", token or ""):
            return nothing
        found = nothing.search([("token", "=", token)], limit=1)
        return (
            found
            if found and consteq(found.token, token) and found._is_open()
            else nothing
        )

    def _get_shifts(self, back=1, ahead=92):
        """The schedule as it was sent, so many days back and ahead."""
        self.ensure_one()
        now = fields.Datetime.now()
        return self.env["pan.planning.schedule"].search(
            [
                ("resource_id", "=", self.resource_id.id),
                ("company_id", "=", self.company_id.id),
                ("stop", ">", now - timedelta(days=back)),
                ("start", "<", now + timedelta(days=ahead)),
            ],
            order="start, id",
        )
