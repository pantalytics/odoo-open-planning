# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from random import randint

from odoo import fields, models


class PlanningRole(models.Model):
    _name = "pan.planning.role"
    _description = "Planning Role"
    _order = "sequence, name, id"

    name = fields.Char(required=True, translate=True)
    color = fields.Integer(default=lambda self: randint(1, 11))
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    resource_ids = fields.Many2many(
        "resource.resource",
        "pan_planning_role_resource_rel",
        "role_id",
        "resource_id",
        "Resources",
    )
    shift_properties_definition = fields.PropertiesDefinition("Shift Properties")

    def copy_data(self, default=None):
        return [
            dict(vals, name=self.env._("%s (copy)", role.name))
            for role, vals in zip(self, super().copy_data(default), strict=True)
        ]
