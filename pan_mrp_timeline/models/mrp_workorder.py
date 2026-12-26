# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import json

from odoo import api, fields, models


class MrpWorkorder(models.Model):
    """The timeline moves a work order with Odoo's own write, which keeps its end, the reservation of the work center
    and the dates of the manufacturing order right."""

    _inherit = "mrp.workorder"

    pan_hours = fields.Float(
        "Expected Hours",
        compute="_compute_pan_hours",
        export_string_translation=False,
    )
    pan_conflict = fields.Char("Conflict", compute="_compute_pan_conflict")
    pan_is_late = fields.Boolean(
        compute="_compute_pan_conflict", export_string_translation=False
    )

    @api.depends("duration_expected")
    def _compute_pan_hours(self):
        for order in self:
            order.pan_hours = order.duration_expected / 60

    @api.depends(
        "json_popover", "blocked_by_workorder_ids.date_finished", "date_start", "state"
    )
    def _compute_pan_conflict(self):
        """What Odoo says about the plan in the list, and a start before the previous work order is finished."""
        for order in self:
            infos = json.loads(order.json_popover or "{}").get("infos") or []
            conflicts = [
                info["msg"] for info in infos if info["color"] == "text-danger"
            ]
            before = order.blocked_by_workorder_ids.filtered(
                lambda other, order=order: (
                    other.state not in ("done", "cancel")
                    and other.date_start
                    and other.date_finished
                    and order.date_start
                    and other.date_start <= order.date_start < other.date_finished
                )
            )
            if before and order.state in ("blocked", "ready"):
                conflicts.append(
                    self.env._(
                        "Starts before %s is finished", ", ".join(before.mapped("name"))
                    )
                )
            order.pan_conflict = "\n".join(conflicts)
            order.pan_is_late = any(info["color"] == "text-warning" for info in infos)

    @api.model
    def _pan_gantt_row_info(self, field_name, values, start, stop):
        info = super()._pan_gantt_row_info(field_name, values, start, stop)
        if field_name == "workcenter_id":
            centers = values.sudo()
            times = centers.resource_id._pan_get_row_info(start, stop)
            for center in centers:
                info[center.id] = {
                    **info.get(center.id, {}),
                    **times.get(center.resource_id.id, {}),
                }
        return info
