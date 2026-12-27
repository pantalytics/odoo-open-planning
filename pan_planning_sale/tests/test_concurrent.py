# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import SUPERUSER_ID
from odoo.addons.pan_planning.tests import test_concurrent
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestSaleConcurrent(test_concurrent.ConcurrentCase):
    def make_line(self, role_id, quantity=8):
        with self.transaction() as env:
            product = env["product.product"].create(
                {
                    "name": self.name,
                    "type": "service",
                    "pan_is_planned": True,
                    "pan_planning_role_id": role_id,
                    "uom_id": env.ref("uom.product_uom_unit").id,
                }
            )
            partner = env["res.partner"].create({"name": self.name})
            order = env["sale.order"].create(
                {
                    "partner_id": partner.id,
                    "company_id": self.company_id,
                    "order_line": [
                        (
                            0,
                            0,
                            {"product_id": product.id, "product_uom_qty": quantity},
                        )
                    ],
                }
            )
            order.action_confirm()
            self.addCleanup(self.remove, partner)
            self.addCleanup(self.remove, product)
            self.addCleanup(self.remove_order, order.id)
            return order.order_line.id

    def remove_order(self, order_id):
        with self.transaction() as env:
            order = env["sale.order"].browse(order_id)
            env["pan.planning.shift"].search(
                [("sale_order_id", "=", order_id)]
            ).unlink()
            order._action_cancel()
            order.unlink()

    def test_auto_plan_of_an_order_from_two_tabs(self):
        line_id = self.make_line(self.give_role(2))

        def auto_plan(env):
            line = env["sale.order.line"].browse(line_id)
            return len(line._pan_auto_plan()["shifts"])

        results = self.together((SUPERUSER_ID, auto_plan), (SUPERUSER_ID, auto_plan))
        self.assertEqual(sorted(results), [0, 1])

    def test_two_orders_for_the_last_one(self):
        """One gets the only resource there is, the other hears that it did not fit."""
        role_id = self.give_role(1)
        line_ids = self.make_line(role_id, 1), self.make_line(role_id, 1)
        period = (
            self.monday + timedelta(hours=9),
            self.monday + timedelta(hours=11),
        )

        def rent(line_id):
            def run(env):
                line = env["sale.order.line"].browse(line_id)
                result = line._pan_auto_plan(*period)
                return len(result["shifts"]), len(result["left"])

            return run

        results = self.together(*((SUPERUSER_ID, rent(id_)) for id_ in line_ids))
        self.assertEqual(sorted(results), [(0, 1), (1, 0)])
