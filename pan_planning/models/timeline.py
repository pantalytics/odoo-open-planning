# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models
from odoo.fields import Domain

from ..tools import PLANNER

# Which field of a resource a filter on shifts is about.
RESOURCE_FIELDS = {
    "resource_id": "id",
    "resource_id.name": "name",
    "resource_type": "resource_type",
    "resource_id.resource_type": "resource_type",
    "role_id": "pan_role_ids",
    "employee_id": "employee_id",
    "department_id": "employee_id.department_id",
    "manager_id": "employee_id.parent_id",
    "user_id": "user_id",
    "company_id": "company_id",
}


class PlanningTimeline(models.AbstractModel):
    """The timeline: rows for who can be planned, with their hours and when they are not there."""

    _name = "pan.planning.timeline"
    _description = "Planning Timeline"

    def _sees_everybody(self):
        return self.env.user.has_group(PLANNER) or any(
            self.env.companies.sudo().mapped("pan_planning_open_all")
        )

    @api.model
    def _get_resource_domain(self, domain):
        """The filter on shifts as a filter on resources: conditions on other things do not hide anybody."""

        def translate(condition):
            name = RESOURCE_FIELDS.get(condition.field_expr)
            if not name:
                return Domain.TRUE
            value = condition.value
            if condition.operator == "any":
                return condition if name == "id" else Domain.TRUE
            if name == "id" and condition.operator in (
                "ilike",
                "like",
                "=ilike",
                "=like",
            ):
                name = "name"
            return Domain(name, condition.operator, value)

        return Domain(domain).map_conditions(translate)

    @api.model
    def _get_row_domain(self, field_name, domain):
        """The same for rows of another field: only what the filter says of that field itself hides a row."""

        def translate(condition):
            if condition.field_expr != field_name:
                return Domain.TRUE
            if condition.operator in ("any", "not any"):
                inside = Domain(condition.value)
                return inside if condition.operator == "any" else ~inside
            name = "display_name" if "like" in condition.operator else "id"
            return Domain(name, condition.operator, condition.value)

        return Domain(domain).map_conditions(translate)

    @api.model
    def _pan_gantt_rows(self, field_name, domain, start, stop):
        if field_name != "resource_id" or not self._sees_everybody():
            return (
                super()._pan_gantt_rows(field_name, domain, start, stop)
                if self._sees_everybody()
                else None
            )
        companies = Domain("company_id", "in", [*self.env.companies.ids, False])
        resources = (
            self.env["resource.resource"]
            .sudo()
            .search(
                self._get_resource_domain(domain) & companies,
                order="resource_type desc, name, id",
            )
        )
        rows = [{"id": resource.id, "name": resource.name} for resource in resources]
        return [{"id": False, "name": self.env._("Open Shifts")}, *rows]

    @api.model
    def _pan_gantt_row_info(self, field_name, values, start, stop):
        if field_name != "resource_id":
            return super()._pan_gantt_row_info(field_name, values, start, stop)
        resources = values.exists()
        info = {
            resource.id: {
                "image": f"/web/image/resource.resource/{resource.id}/avatar_128"
            }
            for resource in resources
            if resource.resource_type == "user"
        }
        for resource, count in self._get_unsent_cancelled(resources, start, stop):
            info.setdefault(resource.id, {})["note"] = self.env._(
                "%s cancelled, not sent", count
            )
        # Who is away when is for planners.
        if self.env.user.has_group(PLANNER):
            for id_, row in resources._pan_get_row_info(start, stop).items():
                info.setdefault(id_, {}).update(row)
        return info

    @api.model
    def _get_unsent_cancelled(self, resources, start, stop):
        """How many deleted shifts these people still count on: they are gone from the timeline, and nothing else
        tells the planner to publish."""
        if self._name != "pan.planning.shift":
            return []
        return self.env["pan.planning.cancelled"]._read_group(
            [
                ("resource_id", "in", resources.ids),
                ("company_id", "in", self.env.companies.ids),
                ("start", ">=", start),
                ("start", "<", stop),
            ],
            ["resource_id"],
            ["__count"],
        )

    @api.model
    def _group_expand_role_id(self, roles, domain):
        return roles.search([]) if self._sees_everybody() else roles
