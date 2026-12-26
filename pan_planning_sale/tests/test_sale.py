# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_planning.tests.common import PlanningCase
from odoo.exceptions import ValidationError
from odoo.tests import Form, tagged


@tagged("post_install", "-at_install")
class TestSale(PlanningCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.planner.group_ids |= cls.env.ref("sales_team.group_sale_salesman_all_leads")
        cls.service = cls.env["product.product"].create(
            {
                "name": "Catering",
                "type": "service",
                "pan_is_planned": True,
                "pan_planning_role_id": cls.kitchen.id,
                "uom_id": cls.env.ref("uom.product_uom_hour").id,
            }
        )
        cls.partner = cls.env["res.partner"].create({"name": "Customer"})

    def order(
        self, quantity=40, uom="uom.product_uom_hour", confirm=True, product=None
    ):
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "company_id": self.company.id,
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "product_id": (product or self.service).id,
                            "product_uom_qty": quantity,
                            "product_uom_id": self.env.ref(uom).id,
                        },
                    )
                ],
            }
        )
        if confirm:
            order.action_confirm()
        return order.order_line

    def to_plan(self):
        """What the list To Plan shows."""
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "pan_planning_sale.action_to_plan"
        )
        domain = [*eval(action["domain"]), ("company_id", "=", self.company.id)]  # noqa: S307
        self.env.invalidate_all()
        return self.env["sale.order.line"].with_user(self.planner).search(domain)

    def test_until_everything_is_planned(self):
        line = self.order(16)
        self.order(8, confirm=False)
        other = self.env["product.product"].create(
            {"name": "Delivery", "type": "service"}
        )
        self.order(8, product=other)
        self.assertEqual(self.to_plan(), line)
        first = self.shift(self.bob, "2030-01-07 08:00", "17:00", sale_line_id=line.id)
        self.assertEqual(self.to_plan(), line)
        self.assertEqual((line.pan_planned_hours, line.pan_to_plan_hours), (8, 8))
        self.assertEqual(first.sale_order_id, line.order_id)
        self.assertEqual(
            (line.order_id.pan_sold_hours, line.order_id.pan_planned_hours), (16, 8)
        )
        self.Shift._copy_week(
            self.at("2030-01-14 12:00").date(), [("id", "=", first.id)]
        )
        self.assertFalse(self.to_plan(), "a copy is planned for the order too")
        first.unlink()
        self.assertEqual(self.to_plan(), line)

    def test_what_is_sold_in_hours(self):
        for quantity, uom, hours in (
            (3, "uom.product_uom_day", 24),
            (5, "uom.product_uom_unit", 5),
            (5, "uom.product_uom_kgm", 0),
        ):
            with self.subTest(uom):
                self.assertEqual(self.order(quantity, uom).pan_sold_hours, hours)

    def test_search_on_nothing_to_plan(self):
        line, draft = self.order(8), self.order(8, confirm=False)
        found = self.env["sale.order.line"].search([("pan_to_plan_hours", "=", 0)])
        self.assertIn(draft, found)
        self.assertNotIn(line, found)

    def test_plan_from_the_list(self):
        line = self.order(8)
        action = line.with_user(self.planner).action_pan_plan()
        shift = self.Shift.with_context(**action["context"])
        with Form(shift) as form:
            form.start = self.at("2030-01-07 08:00")
            form.stop = self.at("2030-01-07 17:00")
        self.assertEqual(
            (form.record.sale_line_id, form.record.role_id), (line, self.kitchen)
        )
        self.assertFalse(self.to_plan())

    def test_an_order_of_another_company(self):
        line = self.order(8)
        other = self.env["res.company"].create({"name": "Other"})
        with self.assertRaises(ValidationError):
            self.env["pan.planning.shift"].create(
                {
                    "company_id": other.id,
                    "start": self.at("2030-01-07 08:00"),
                    "stop": self.at("2030-01-07 17:00"),
                    "sale_line_id": line.id,
                }
            )

    def test_an_employee_does_not_see_the_order(self):
        self.assertNotIn("sale_line_id", self.env["pan.planning.schedule"]._fields)

    def test_an_order_line_changes_nothing_for_the_employee(self):
        line = self.order(8)
        shift = self.published(self.bob, "2030-01-07 08:00", "17:00")
        shift.sale_line_id = line
        self.assertFalse(shift.to_resend)
