# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models


class ResourceResource(models.Model):
    _inherit = "resource.resource"

    pan_role_ids = fields.Many2many(
        "pan.planning.role",
        "pan_planning_role_resource_rel",
        "resource_id",
        "role_id",
        "Planning Roles",
    )
    pan_default_role_id = fields.Many2one(
        "pan.planning.role",
        "Default Planning Role",
        compute="_compute_pan_default_role_id",
        store=True,
        readonly=False,
        domain="[('id', 'in', pan_role_ids)]",
    )

    @api.depends("pan_role_ids")
    def _compute_pan_default_role_id(self):
        for resource in self:
            if resource.pan_default_role_id not in resource.pan_role_ids:
                resource.pan_default_role_id = resource.pan_role_ids[:1]

    @api.model
    def action_pan_new_employee(self):
        """A person to plan is an employee; making one needs the right to do so in Employees."""
        self.env["hr.employee"].check_access("create")
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("New Employee"),
            "res_model": "hr.employee",
            "views": [(False, "form")],
            "target": "current",
        }

    def write(self, vals):
        leaving = (
            self.filtered("active") if vals.get("active") is False else self.browse()
        )
        result = super().write(vals)
        if leaving:
            # What somebody who is gone still had to do is open again.
            shifts = self.env["pan.planning.shift"].sudo()
            # It is still what its repeat says: who takes over the repeat gets it too.
            shifts = shifts.with_context(pan_planning_generating=True)
            shifts.search(
                [
                    ("resource_id", "in", leaving.ids),
                    ("start", ">", fields.Datetime.now()),
                ]
            ).write(
                {
                    "resource_id": False,
                    "state": "draft",
                    "swap_requested": False,
                }
            )
        return result

    @api.ondelete(at_uninstall=False)
    def _unlink_pan_forget(self):
        """Nobody can be told any more that a shift went to somebody else."""
        shifts = self.env["pan.planning.shift"].sudo()
        shifts.search([("sent_resource_id", "in", self.ids)])._forget_sent()
