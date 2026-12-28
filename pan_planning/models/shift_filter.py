# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models
from odoo.fields import Domain

# What says something of a person or a material, and so nothing of an open shift.
OF_SOMEBODY = {
    "resource_id",
    "resource_type",
    "employee_id",
    "department_id",
    "manager_id",
    "user_id",
}


class PlanningShift(models.Model):
    """The filter of the timeline: one on people leaves the open shifts, which are there to give to them."""

    _inherit = "pan.planning.shift"

    @api.model
    def _get_timeline_domain(self, domain):
        """The shifts on the timeline with this filter, for the timeline itself and for each of its buttons: what the
        filter finds, and the open shifts that meet all that is not about somebody."""
        domain = Domain(domain or Domain.TRUE)

        def translate(condition):
            if condition.field_expr.split(".")[0] not in OF_SOMEBODY:
                return condition
            # Is set or is not set is a question about open shifts.
            if condition.operator in ("=", "!=") and not condition.value:
                return condition
            if condition.operator in ("in", "not in") and not all(condition.value):
                return condition
            return Domain.TRUE

        rest = domain.map_conditions(translate)
        return domain | (Domain("resource_id", "=", False) & rest)

    @api.model
    @api.readonly
    def pan_gantt_load(self, domain, *args, **kwargs):
        return super().pan_gantt_load(
            self._get_timeline_domain(domain), *args, **kwargs
        )
