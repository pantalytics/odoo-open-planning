# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models


class ResUsers(models.Model):
    _inherit = "res.users"

    def _pan_get_user_row_info(self, start, stop):
        """As ``_pan_get_row_info`` of resources, by user id. Somebody without a resource works by the calendar of the
        company, as Odoo's own calendars show it."""
        resources = self._pan_get_user_resources()
        known = {id_: resource for id_, resource in resources.items() if resource.id}
        Resource = self.env["resource.resource"].sudo()
        info = Resource.concat(*known.values())._pan_get_row_info(start, stop)
        result = {id_: info.get(resource.id, {}) for id_, resource in known.items()}
        others = [id_ for id_ in resources if id_ not in known]
        if others:
            nobody = resources[others[0]]
            of_company = nobody._pan_get_row_info(start, stop).get(nobody.id, {})
            result.update(dict.fromkeys(others, of_company))
        return result

    def _pan_get_user_resources(self):
        """``{user id: resource}``, that of the company somebody works in now when they have more."""
        Resource = self.env["resource.resource"].sudo()
        company = self.env.company
        found = {}
        for resource in Resource.search([("user_id", "in", self.ids)], order="id"):
            known = found.get(resource.user_id.id)
            if not known or (
                resource.company_id == company and known.company_id != company
            ):
                found[resource.user_id.id] = resource
        others = [id_ for id_ in self.ids if id_ not in found]
        if others:
            found.update(dict.fromkeys(others, self._pan_get_company_resource()))
        return found

    @api.model
    def _pan_get_company_resource(self):
        """Stands for somebody who works by the calendar of the company."""
        company = self.env.company
        return (
            self.env["resource.resource"]
            .sudo()
            .new(
                {
                    "name": company.name,
                    "company_id": company.id,
                    "calendar_id": company.resource_calendar_id.id,
                    "tz": self.env.user.tz or "UTC",
                }
            )
        )
