# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    def _load_menus_blacklist(self):
        """No Everybody for who sees nobody there but themselves."""
        result = super()._load_menus_blacklist()
        everybody = self.env.ref(
            "pan_planning.menu_everybody", raise_if_not_found=False
        )
        if everybody and not any(
            self.env.user.sudo().company_ids.mapped("pan_planning_open_all")
        ):
            result.append(everybody.id)
        return result
