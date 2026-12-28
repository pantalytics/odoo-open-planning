# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models


class MrpProduction(models.Model):
    _inherit = "mrp.production"

    pan_is_planned = fields.Boolean(
        compute="_compute_pan_is_planned", export_string_translation=False
    )
    pan_is_fixed = fields.Boolean(
        compute="_compute_pan_is_planned", export_string_translation=False
    )

    pan_to_plan = fields.Boolean(
        compute="_compute_pan_is_planned", export_string_translation=False
    )

    @api.depends("is_planned", "state", "workorder_ids.state")
    def _compute_pan_is_planned(self):
        """With planned work orders the length is theirs, and once one has started Odoo moves the order no more."""
        for order in self:
            order.pan_is_planned = order.is_planned and bool(order.workorder_ids)
            # Where Odoo's form has the button Plan.
            order.pan_to_plan = (
                order.state in ("confirmed", "progress", "to_close")
                and bool(order.workorder_ids)
                and not order.is_planned
            )
            order.pan_is_fixed = order.state in ("to_close", "done", "cancel") or (
                order.pan_is_planned
                and any(
                    state in ("progress", "done")
                    for state in order.workorder_ids.mapped("state")
                )
            )

    def pan_gantt_write(self, vals, seen):
        """Odoo takes the plan of the work orders away when an order gets another start. Here it gets one again, from
        that start: somebody who drags an order wants it at another time, not without a plan."""
        planned = self.filtered("is_planned")
        result = super().pan_gantt_write(vals, seen)
        if not self.env.context.get("pan_gantt_is_one_of_many"):
            planned._pan_plan_again()
        return result

    @api.model
    def pan_gantt_write_many(self, changes):
        """Every one has left its old place at the work centers before the first gets a new one."""
        planned = self.browse(id_ for id_, __, __ in changes).filtered("is_planned")
        result = super().pan_gantt_write_many(changes)
        planned._pan_plan_again()
        return result

    def _pan_plan_again(self):
        unplanned = self.filtered(lambda order: not order.is_planned)
        unplanned.sorted("date_start").button_plan()
