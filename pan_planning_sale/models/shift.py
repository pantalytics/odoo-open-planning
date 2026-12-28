# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain


class PlanningShift(models.Model):
    """A shift for a service that was sold. For planners; employees do not see for which order it is."""

    _inherit = "pan.planning.shift"

    sale_line_id = fields.Many2one(
        "sale.order.line",
        "Order Line",
        index="btree_not_null",
        ondelete="set null",
        domain="[('state', '=', 'sale'), ('product_id.pan_is_planned', '=', True), ('company_id', '=', company_id)]",
    )
    sale_order_id = fields.Many2one(
        related="sale_line_id.order_id", store=True, index="btree_not_null"
    )

    @api.model
    def default_get(self, field_names):
        """A new shift on an order is for what is still to be planned of it. With more than one line the form asks."""
        values = super().default_get(field_names)
        # The order follows from its line.
        values.pop("sale_order_id", None)
        order = self.env["sale.order"].browse(
            self.env.context.get("default_sale_order_id") or []
        )
        if order and "sale_line_id" in field_names and not values.get("sale_line_id"):
            lines = order.order_line.filtered("product_id.pan_is_planned")
            line = lines.filtered("pan_to_plan_hours") or lines
            line = line if len(line) == 1 else line.browse()
            role = line.product_id.pan_planning_role_id
            values["sale_line_id"] = line.id
            if lines:
                values["company_id"] = order.company_id.id
            if role and not values.get("role_id"):
                values["role_id"] = role.id
        return values

    @api.model_create_multi
    def create(self, vals_list):
        is_days = [bool(vals.get("fill_until")) for vals in vals_list]
        shifts = super().create(vals_list)
        for shift, is_day in zip(shifts, is_days, strict=True):
            if is_day:
                shift._check_on_order()
        return shifts

    @api.model
    def action_create_days(self, values, days):
        ids = super().action_create_days(values, days)
        self.browse(ids)._check_on_order()
        return ids

    def _check_on_order(self):
        """Days that are planned on an order are for a line of it, also when somebody has to say which."""
        order = self.env["sale.order"].browse(
            self.env.context.get("default_sale_order_id") or []
        )
        if order and any(shift.sale_order_id != order for shift in self):
            raise ValidationError(
                self.env._(
                    "Choose the order line for %s. With several orders at once, plan this one on its own.",
                    order.display_name,
                )
            )

    @api.onchange("sale_line_id")
    def _onchange_sale_line_id(self):
        if self.sale_line_id and not self.role_id:
            self.role_id = self.sale_line_id.product_id.pan_planning_role_id

    @api.model
    def _pan_gantt_rows(self, field_name, domain, start, stop):
        """An order with something to plan has a row, before there is a shift for it."""
        Order = self.env["sale.order"]
        if field_name != "sale_order_id" or not Order.has_access("read"):
            return super()._pan_gantt_rows(field_name, domain, start, stop)
        lines = Domain("pan_to_plan_hours", ">", 0)
        orders = Order.search(
            self._get_row_domain("sale_order_id", domain)
            & Domain("company_id", "in", self.env.companies.ids)
            & Domain("order_line", "any", lines)
        )
        return [{"id": order.id, "name": order.display_name} for order in orders]

    @api.model
    def _get_copied_fields(self):
        return [*super()._get_copied_fields(), "sale_line_id"]

    @api.constrains("sale_line_id", "company_id")
    def _check_sale_company(self):
        for shift in self.sudo():
            if shift.sale_line_id and shift.sale_line_id.company_id != shift.company_id:
                raise ValidationError(
                    self.env._(
                        "%s is of another company.", shift.sale_order_id.display_name
                    )
                )

    def _pan_get_tracks(self):
        """The shifts of one order line, per unit that is sold for a period. One after the other is one unit, as when
        the planner split a shift; at the same time is one more. A few minutes to take over are not."""

        def is_beside(shift, other):
            together = min(shift.stop, other.stop) - max(shift.start, other.start)
            length = min(shift.stop - shift.start, other.stop - other.start)
            return together * 2 >= length

        tracks = []
        for shift in self.sorted(lambda shift: (shift.start, shift.id)):
            for index, track in enumerate(tracks):
                if not any(is_beside(shift, other) for other in track):
                    tracks[index] = track | shift
                    break
            else:
                tracks.append(shift)
        return tracks
