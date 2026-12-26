# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models
from odoo.addons.pan_planning.tools import PLANNER


class ResourceResource(models.Model):
    """Odoo makes working time off of leave that is approved, and Planning counts with that by itself. What is only
    asked for changes nothing yet: it is drawn, and lighter."""

    _inherit = "resource.resource"

    def _pan_get_closed(self, start, stop, tz, work, leaves):
        result = super()._pan_get_closed(start, stop, tz, work, leaves)
        # The timelines of other apps ask too: what somebody asked for is between them and their planner.
        if not self.env.user.has_group(PLANNER):
            return result
        asked = (
            self.env["hr.leave"]
            .sudo()
            .search(
                [
                    ("employee_id.resource_id", "in", self.ids),
                    ("state", "in", ["confirm", "validate1"]),
                    ("holiday_status_id.time_type", "=", "leave"),
                    ("date_from", "<", stop),
                    ("date_to", ">", start),
                ],
                order="date_from, id",
            )
        )
        for leave in asked:
            resource = leave.employee_id.resource_id
            away = (leave.date_from, leave.date_to, self.env._("Time Off Asked"), True)
            result[resource.id] += resource._pan_get_away(start, stop, tz, work, [away])
        return result
