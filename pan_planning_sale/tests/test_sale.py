# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_planning.tests.common import PlanningCase
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import Form, tagged


class SaleCase(PlanningCase):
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


@tagged("post_install", "-at_install")
class TestSale(SaleCase):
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

    def plan(self, line):
        """The form behind Plan, saved as it opens."""
        action = line.with_user(self.planner).action_pan_plan()
        with Form(self.Shift.with_context(**action["context"])) as form:
            pass
        return form.record

    def assertPlanned(self, shift, start, stop, hours):
        self.assertEqual(
            (shift.start, shift.stop, shift.allocated_hours),
            (self.at(start), self.at(stop), hours),
        )

    def test_plan_from_the_list(self):
        """Today is Wednesday 2 January."""
        line = self.order(8)
        shift = self.plan(line)
        self.assertEqual((shift.sale_line_id, shift.role_id), (line, self.kitchen))
        self.assertPlanned(shift, "2030-01-03 08:00", "2030-01-03 17:00", 8)
        self.assertFalse(self.to_plan())

    def test_plan_on_the_delivery_date(self):
        line = self.order(12)
        line.order_id.commitment_date = self.at("2030-01-10 23:30")
        self.assertPlanned(self.plan(line), "2030-01-10 08:00", "2030-01-11 12:00", 12)
        line = self.order(12)
        line.order_id.commitment_date = self.at("2030-01-12 10:00")
        self.assertPlanned(self.plan(line), "2030-01-12 09:00", "2030-01-12 17:00", 8)
        line = self.order(4)
        line.order_id.commitment_date = self.at("2029-12-20 10:00")
        self.assertPlanned(self.plan(line), "2030-01-03 08:00", "2030-01-03 12:00", 4)

    def test_plan_after_a_closing_day_and_the_weekend(self):
        self.leave(None, "2030-01-03 00:00", "2030-01-05 00:00")
        shift = self.plan(self.order(40))
        self.assertPlanned(shift, "2030-01-07 08:00", "2030-01-11 17:00", 40)

    def test_plan_without_working_hours(self):
        self.calendar.attendance_ids.unlink()
        shift = self.plan(self.order(40))
        self.assertEqual(shift.start, self.at("2030-01-03 09:00"))
        self.assertEqual(shift.stop, self.at("2030-01-03 17:00"))

    def test_what_is_delivered_needs_no_shift(self):
        line, half = self.order(8), self.order(8)
        line.qty_delivered = 8
        half.qty_delivered = 4
        self.assertEqual(self.to_plan(), half)
        self.assertEqual((line.pan_to_plan_hours, half.pan_to_plan_hours), (0, 8))

    def test_the_planner_hears_of_a_cancelled_order(self):
        line = self.order(24)
        shifts = self.Shift.union(
            *(
                self.shift(self.bob, f"{day} 08:00", "17:00", sale_line_id=line.id)
                for day in ("2030-01-07", "2030-01-08", "2030-01-01")
            )
        )
        shifts._publish()
        self.order(8).order_id._action_cancel()
        told = self.env["mail.message"].search([], order="id desc", limit=1)
        self.assertNotIn("cancelled", told.subject or "")
        line.order_id._action_cancel()
        told = self.env["mail.message"].search([("subject", "ilike", "still planned")])
        self.assertEqual(
            told.mapped("subject"),
            [f"{line.order_id.name} is cancelled, shifts still planned: 2"],
        )
        self.assertEqual(told.notified_partner_ids, self.planner.partner_id)
        self.assertEqual(shifts.mapped("state"), ["published"] * 3)
        found = self.Shift.search([("sale_order_id.state", "=", "cancel")])
        self.assertEqual(found, shifts)

    def test_services_from_the_side_of_the_role(self):
        manager = self.make_user("manager", "pan_planning.group_manager")
        delivery = self.env["product.template"].create(
            {"name": "Delivery", "type": "service"}
        )
        kitchen, bar = (role.with_user(manager) for role in (self.kitchen, self.bar))
        catering = self.service.product_tmpl_id
        self.assertEqual(kitchen.service_ids, catering)
        with self.assertRaises(AccessError):
            delivery.with_user(manager).pan_is_planned = True
        with Form(bar) as form:
            form.service_ids.add(delivery)
            form.service_ids.add(catering)
        self.assertEqual((delivery | catering).mapped("pan_planning_role_id"), self.bar)
        self.assertTrue(delivery.pan_is_planned)
        self.env.invalidate_all()
        self.assertFalse(kitchen.service_ids, "a service has one role")
        bar.service_ids = delivery
        self.assertFalse(catering.pan_planning_role_id)
        with self.assertRaises(AccessError):
            bar.with_user(self.planner).service_ids = catering

    def test_a_row_for_an_order_with_something_to_plan(self):
        line, other = self.order(8), self.order(8)
        self.order(8, confirm=False)
        self.shift(self.bob, "2030-01-07 08:00", "17:00", sale_line_id=other.id)

        def rows(domain=()):
            found = self.Shift._pan_gantt_rows(
                "sale_order_id", list(domain), None, None
            )
            return [row["id"] for row in found]

        self.assertEqual(rows(), line.order_id.ids)
        self.assertEqual(rows([("sale_order_id", "=", other.order_id.id)]), [])
        self.assertEqual(rows([("resource_id", "=", self.ann.id)]), line.order_id.ids)

    def test_a_new_shift_on_the_row_of_an_order(self):
        line = self.order(8)
        with Form(
            self.Shift.with_context(
                default_sale_order_id=line.order_id.id,
                default_start="2030-01-07 08:00:00",
                default_stop="2030-01-07 12:00:00",
            )
        ) as form:
            pass
        shift = form.record
        self.assertEqual((shift.sale_line_id, shift.role_id), (line, self.kitchen))
        self.assertEqual(shift.sale_order_id, line.order_id)

    def test_days_chosen_on_the_row_of_an_order(self):
        line = self.order(8)
        ids = self.Shift.action_fill_rows(
            {}, [[{"sale_order_id": line.order_id.id}, ["2030-01-07", "2030-01-08"]]]
        )
        shifts = self.Shift.browse(ids)
        self.assertEqual((len(shifts), shifts.sale_line_id), (2, line))

    def test_days_on_an_order_with_more_lines(self):
        """The form asks for the line; without it nothing is made."""
        line, simple = self.order(80), self.order(80)
        order = line.order_id
        second = line.copy({"order_id": order.id})
        days = ["2030-01-07", "2030-01-08"]
        row, other = (
            [{"sale_order_id": one.id}, days] for one in (order, simple.order_id)
        )
        Shift = self.Shift.with_user(self.planner)
        with self.assertRaisesRegex(ValidationError, order.name):
            Shift.action_fill_rows({}, [other, row])
        with self.assertRaisesRegex(ValidationError, order.name):
            Shift.action_fill_rows({"sale_line_id": simple.id}, [row])
        in_calendar = Shift.with_context(**order.action_pan_shifts()["context"])
        with self.assertRaisesRegex(ValidationError, order.name):
            in_calendar.action_create_days({}, days)
        view = "pan_planning.shift_form_days"
        with self.assertRaisesRegex(AssertionError, "sale_line_id"):
            Form(in_calendar, view).save()
        form = Form(in_calendar, view)
        form.sale_line_id = second
        self.assertEqual(form.role_id, self.kitchen)
        values = {"sale_line_id": second.id}
        for ids in (
            Shift.action_fill_rows(values, [row]),
            in_calendar.action_create_days(values, days),
        ):
            shifts = self.Shift.browse(ids)
            self.assertEqual((len(shifts), shifts.sale_line_id), (2, second))

    def test_every_day_until_on_an_order_with_more_lines(self):
        line = self.order(80)
        second = line.copy({"order_id": line.order_id.id})
        Shift = self.Shift.with_user(self.planner).with_context(
            default_sale_order_id=line.order_id.id
        )
        values = {
            "company_id": self.company.id,
            "start": self.at("2030-01-07 08:00"),
            "stop": self.at("2030-01-07 17:00"),
            "fill_until": "2030-01-09",
        }
        with self.assertRaisesRegex(ValidationError, line.order_id.name):
            Shift.create({**values, "sale_line_id": False})
        Shift.create({**values, "sale_line_id": second.id})
        shifts = self.Shift.search([("sale_order_id", "=", line.order_id.id)])
        self.assertEqual((len(shifts), shifts.sale_line_id), (3, second))

    def new(self, order):
        """Planned on the order, and then New."""
        action = order.with_user(self.planner).action_pan_shifts()
        return Form(
            self.Shift.with_context(
                default_start="2030-01-07 08:00:00",
                default_stop="2030-01-07 12:00:00",
                **action["context"],
            )
        )

    def test_a_new_shift_from_the_order(self):
        line = self.order(8)
        shift = self.new(line.order_id).save()
        self.assertEqual((shift.sale_line_id, shift.role_id), (line, self.kitchen))

    def test_a_new_shift_from_an_order_with_more_lines(self):
        """The form asks which one, or the shift is not on the order. The role comes along."""
        line = self.order(8)
        order = line.order_id
        second = line.copy({"order_id": order.id})
        form = self.new(order)
        self.assertFalse(form.sale_line_id)
        with self.assertRaisesRegex(AssertionError, "sale_line_id"):
            form.save()
        form.sale_line_id = second
        form.stop = self.at("2030-01-07 17:00")
        form.start = self.at("2030-01-07 08:00")
        shift = form.save()
        self.assertEqual((shift.sale_line_id, shift.role_id), (second, self.kitchen))
        self.assertEqual(self.new(order).sale_line_id, line, "the one that is left")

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
