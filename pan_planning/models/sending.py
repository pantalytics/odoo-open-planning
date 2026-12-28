# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class PlanningSending(models.Model):
    """What was sent, when, by whom and to whom."""

    _name = "pan.planning.sending"
    _description = "Planning Sending"
    _order = "create_date desc, id desc"
    _rec_name = "first_day"

    company_id = fields.Many2one("res.company", required=True, index=True)
    first_day = fields.Date("From")
    last_day = fields.Date("To")
    include_open = fields.Boolean("Open Shifts")
    note = fields.Text()
    shift_count = fields.Integer("Shifts")
    create_uid = fields.Many2one("res.users", "Sent By", readonly=True)
    create_date = fields.Datetime("Sent On", readonly=True)
    line_ids = fields.One2many("pan.planning.sending.line", "sending_id", "Recipients")


class PlanningSendingLine(models.Model):
    _name = "pan.planning.sending.line"
    _description = "Planning Sending Recipient"
    _order = "is_mailed, id"

    sending_id = fields.Many2one(
        "pan.planning.sending", required=True, index=True, ondelete="cascade"
    )
    resource_id = fields.Many2one(
        "resource.resource", "Resource", required=True, ondelete="cascade", index=True
    )
    email = fields.Char()
    is_mailed = fields.Boolean("Mailed")
    new_count = fields.Integer("New")
    changed_count = fields.Integer("Changed")
    cancelled_count = fields.Integer("Cancelled")


class PlanningCancelled(models.Model):
    """A shift somebody was told about and that was deleted: it stays on their schedule until the next sending tells
    them."""

    _name = "pan.planning.cancelled"
    _description = "Deleted Shift to Tell About"
    _order = "start, id"

    company_id = fields.Many2one("res.company", required=True, index=True)
    resource_id = fields.Many2one(
        "resource.resource", required=True, ondelete="cascade"
    )
    role_id = fields.Many2one("pan.planning.role", ondelete="set null")
    start = fields.Datetime(required=True)
    stop = fields.Datetime(required=True)
    note = fields.Text()
    allocated_hours = fields.Float("Hours")
    properties = fields.Json()
    # Of the shift that is gone, for a calendar app that knows it by that.
    shift_number = fields.Integer()
