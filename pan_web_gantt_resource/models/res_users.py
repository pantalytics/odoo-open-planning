# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models


class ResUsers(models.Model):
    _inherit = "res.users"

    def _pan_get_user_row_info(self, start, stop):
        """As ``_pan_get_row_info`` of resources, by user id. Somebody without a resource works by the calendar of the
        company, as Odoo's own calendars show it."""
        Resource = self.env["resource.resource"].sudo()
        company = self.env.company
        found = {}
        for resource in Resource.search([("user_id", "in", self.ids)], order="id"):
            known = found.get(resource.user_id.id)
            if not known or (
                resource.company_id == company and known.company_id != company
            ):
                found[resource.user_id.id] = resource
        resources = Resource.concat(*found.values())
        info = resources._pan_get_row_info(start, stop)
        result = {id_: info.get(resource.id, {}) for id_, resource in found.items()}
        others = [id_ for id_ in self.ids if id_ not in found]
        if others:
            nobody = Resource.new(
                {
                    "name": company.name,
                    "company_id": company.id,
                    "calendar_id": company.resource_calendar_id.id,
                    "tz": self.env.user.tz or "UTC",
                }
            )
            of_company = nobody._pan_get_row_info(start, stop).get(nobody.id, {})
            result.update(dict.fromkeys(others, of_company))
        return result
