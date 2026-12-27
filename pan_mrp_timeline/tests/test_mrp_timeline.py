# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime, timedelta

from lxml import etree

from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import Form, TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger
from odoo.tools.safe_eval import safe_eval

DATES = ("date_start", "date_finished")
WEEK = {
    "start": "2030-01-07 00:00:00",
    "stop": "2030-01-14 00:00:00",
    "first_day": "2030-01-07",
    "last_day": "2030-01-13",
    "scale": "week",
}


@tagged("post_install", "-at_install")
class TestMrpTimeline(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.tz = "UTC"
        cls.env.user.group_ids |= cls.env.ref("mrp.group_mrp_routings")
        cls.env.user.group_ids |= cls.env.ref("mrp.group_mrp_workorder_dependencies")
        cls.user = new_test_user(cls.env, "timeline_mrp", groups="mrp.group_mrp_user")
        calendar = cls.env["resource.calendar"].create(
            {"name": "40 hours", "tz": "UTC"}
        )
        cls.saw, cls.paint = cls.env["mrp.workcenter"].create(
            [
                {
                    "name": name,
                    "resource_calendar_id": calendar.id,
                    "time_start": 0,
                    "time_stop": 0,
                }
                for name in ("Saw", "Paint")
            ]
        )
        cls.product = cls.env["product.product"].create(
            {"name": "Table", "is_storable": True}
        )
        cls.bom = cls.env["mrp.bom"].create(
            {
                "product_tmpl_id": cls.product.product_tmpl_id.id,
                "allow_operation_dependencies": True,
                "operation_ids": [
                    Command.create(
                        {
                            "name": name,
                            "workcenter_id": center.id,
                            "time_mode": "manual",
                            "time_cycle_manual": 120,
                        }
                    )
                    for name, center in (("Cut", cls.saw), ("Coat", cls.paint))
                ],
            }
        )
        cut, coat = cls.bom.operation_ids
        coat.blocked_by_operation_ids = cut

    def order(self, start="2030-01-08 08:00:00", plan=True):
        order = self.env["mrp.production"].create(
            {
                "product_id": self.product.id,
                "bom_id": self.bom.id,
                "product_qty": 1,
                "date_start": start,
            }
        )
        order.action_confirm()
        if plan:
            order.button_plan()
        return order

    def load(self, model="mrp.workorder", group_by="workcenter_id", user=None):
        Model = self.env[model].with_user(user or self.env.user)
        return Model.pan_gantt_load(
            [],
            ["display_name", "pan_conflict"] if model == "mrp.workorder" else ["name"],
            *DATES,
            [group_by],
            WEEK,
        )

    # -------------------------------------------------------------------------------------------- work orders

    def test_every_work_center_with_its_hours(self):
        order = self.order()
        result = self.load(user=self.user)
        rows = [row["id"] for row in result["rows"]]
        self.assertTrue({self.saw.id, self.paint.id} <= set(rows))
        self.assertEqual(result["info"][self.saw.id]["capacity"], 40)
        self.assertEqual(
            result["info"][self.saw.id]["unavailable"],
            [(datetime(2030, 1, 12), datetime(2030, 1, 14), False)],
        )
        ids = {record["id"] for record in result["records"]}
        self.assertTrue(set(order.workorder_ids.ids) <= ids)
        self.assertEqual(order.workorder_ids[0].pan_hours, 2)

    def test_moving_a_work_order_keeps_the_plan_right(self):
        order = self.order()
        cut, coat = order.workorder_ids
        self.assertEqual(cut.date_start, datetime(2030, 1, 8, 8))
        self.assertEqual(coat.date_start, datetime(2030, 1, 8, 10))
        self.assertFalse((cut | coat).filtered("pan_conflict"))
        seen = {
            "date_start": "2030-01-08 08:00:00",
            "date_finished": "2030-01-08 10:00:00",
            "workcenter_id": self.saw.id,
        }
        cut.with_user(self.user).pan_gantt_write(
            {
                "date_start": "2030-01-08 11:00:00",
                "date_finished": "2030-01-08 13:00:00",
            },
            seen,
        )
        # The two hours go around the break, and the work center is taken then.
        self.assertEqual(cut.date_start, datetime(2030, 1, 8, 11))
        self.assertEqual(cut.date_finished, datetime(2030, 1, 8, 14))
        self.assertEqual(cut.leave_id.date_from, cut.date_start)
        self.assertEqual(cut.leave_id.date_to, cut.date_finished)
        # What comes after it stays where it is, and says so. It is the first now, so the order starts with it.
        self.assertEqual(coat.date_start, datetime(2030, 1, 8, 10))
        self.assertEqual(order.date_start, coat.date_start)
        self.assertEqual(order.date_finished, cut.date_finished)
        self.assertIn("Scheduled before the previous work order", coat.pan_conflict)
        self.assertFalse(cut.pan_conflict)
        with self.assertRaisesRegex(UserError, "Somebody changed this"):
            cut.pan_gantt_write({"date_start": "2030-01-08 09:00:00"}, seen)

    def test_starts_before_the_previous_one_is_finished(self):
        cut, coat = self.order().workorder_ids
        coat.pan_gantt_write(
            {
                "date_start": "2030-01-08 09:00:00",
                "date_finished": "2030-01-08 11:00:00",
            },
            {},
        )
        self.assertEqual(coat.pan_conflict, "Starts before Cut is finished")

    def three(self):
        """Two work orders side by side, and one that waits for both."""
        self.bom.operation_ids[1].blocked_by_operation_ids = False
        self.bom.operation_ids = [
            Command.create(
                {
                    "name": "Pack",
                    "workcenter_id": self.saw.id,
                    "time_mode": "manual",
                    "time_cycle_manual": 60,
                    "blocked_by_operation_ids": [
                        Command.set(self.bom.operation_ids.ids)
                    ],
                }
            )
        ]
        return self.order()

    def test_starts_before_one_of_the_two_it_waits_for(self):
        """Odoo's list only says it when the work order comes before all of them."""
        cut, coat, pack = self.three().workorder_ids
        self.assertFalse(pack.pan_conflict)
        coat.pan_gantt_write(
            {
                "date_start": "2030-01-10 08:00:00",
                "date_finished": "2030-01-10 10:00:00",
            },
            {},
        )
        self.env.invalidate_all()
        self.assertEqual(pack.pan_conflict, "Starts before Coat is finished")

    def test_the_order_lasts_from_the_first_to_the_last(self):
        """Whichever they are, and what goes in and comes out follows."""
        order = self.three()
        cut, coat, pack = order.workorder_ids
        coat.pan_gantt_write(
            {
                "date_start": "2030-01-10 08:00:00",
                "date_finished": "2030-01-10 10:00:00",
            },
            {},
        )
        self.assertEqual(order.date_start, cut.date_start)
        self.assertEqual(order.date_finished, coat.date_finished)
        self.assertEqual(order.move_finished_ids.date, coat.date_finished)
        cut.with_user(self.user).pan_gantt_write(
            {
                "date_start": "2030-01-14 08:00:00",
                "date_finished": "2030-01-14 10:00:00",
            },
            {},
        )
        self.assertEqual(order.date_start, pack.date_start)
        self.assertEqual(order.date_finished, cut.date_finished)
        # A plan Odoo knows as such.
        self.assertTrue(order.is_planned)
        self.assertEqual(len(order.workorder_ids.leave_id), 3)

    def test_two_at_the_same_time_at_one_work_center(self):
        first, second = self.order(), self.order()
        one, other = first.workorder_ids[0], second.workorder_ids[0]
        self.assertFalse(one.pan_conflict or other.pan_conflict)
        other.pan_gantt_write(
            {
                "date_start": "2030-01-08 09:00:00",
                "date_finished": "2030-01-08 11:00:00",
            },
            {},
        )
        self.env.invalidate_all()
        self.assertIn("Planned at the same time", one.pan_conflict)
        self.assertIn("Planned at the same time", other.pan_conflict)

    def test_to_another_work_center(self):
        cut = self.order().workorder_ids[0]
        cut.pan_gantt_write({"workcenter_id": self.paint.id}, {})
        self.assertEqual(cut.leave_id.resource_id, self.paint.resource_id)

    # ----------------------------------------------------------------------------------- manufacturing orders

    def test_moving_a_planned_order_plans_it_again(self):
        order = self.order()
        self.assertTrue(order.pan_is_planned)
        order.with_user(self.user).pan_gantt_write(
            {
                "date_start": "2030-01-10 08:00:00",
                "date_finished": "2030-01-10 12:00:00",
            },
            {"date_start": "2030-01-08 08:00:00"},
        )
        self.assertTrue(order.is_planned)
        cut, coat = order.workorder_ids
        self.assertEqual(cut.date_start, datetime(2030, 1, 10, 8))
        self.assertEqual(coat.date_start, datetime(2030, 1, 10, 10))
        self.assertEqual(order.date_finished, datetime(2030, 1, 10, 12))
        # One without a plan does not get one.
        loose = self.order(plan=False)
        loose.pan_gantt_write({"date_start": "2030-01-10 08:00:00"}, {})
        self.assertFalse(loose.is_planned or loose.pan_is_planned)

    def move(self, records, days):
        """As a drag of several: the first listed first, whichever way they go."""
        change = [
            [
                record.id,
                {name: str(record[name] + timedelta(days=days)) for name in DATES},
                {name: str(record[name]) for name in DATES},
            ]
            for record in records
        ]
        records.browse().with_user(self.user).pan_gantt_write_many(change)

    def test_orders_that_move_together_keep_their_distance(self):
        orders = self.order() | self.order("2030-01-09 08:00:00")
        # The second one is where the first one goes, also when it paints first.
        orders |= self.order("2030-01-09 13:00:00")
        works = orders.workorder_ids
        for days in (1, -1):
            for records in (orders, orders[::-1]):
                before = {work: [work[name] for name in DATES] for work in works}
                self.move(records, days)
                self.assertEqual(
                    {work: [work[name] for name in DATES] for work in works},
                    {
                        work: [moment + timedelta(days=days) for moment in moments]
                        for work, moments in before.items()
                    },
                )
                self.assertTrue(all(orders.mapped("is_planned")))
                days = -days

    def test_work_orders_that_move_together_keep_their_distance(self):
        orders = self.order() | self.order("2030-01-09 08:00:00")
        works = orders.workorder_ids
        for days in (1, -1):
            before = {one: [one[name] for name in DATES] for one in [*works, *orders]}
            self.move(works, days)
            for one, moments in before.items():
                self.assertEqual(
                    [one[name] for name in DATES],
                    [moment + timedelta(days=days) for moment in moments],
                )
            for work in works:
                self.assertEqual(work.leave_id.date_from, work.date_start)
            self.assertFalse(works.filtered("pan_conflict"))

    def test_a_planned_order_without_work_orders_stays_planned(self):
        self.bom.operation_ids.unlink()
        order = self.order()
        self.assertTrue(order.is_planned)
        self.assertFalse(order.workorder_ids)
        order.with_user(self.user).pan_gantt_write(
            {
                "date_start": "2030-01-10 08:00:00",
                "date_finished": "2030-01-10 09:00:00",
            },
            {},
        )
        self.assertTrue(order.is_planned)
        self.assertEqual(order.date_start, datetime(2030, 1, 10, 8))
        self.assertEqual(order.date_finished, datetime(2030, 1, 10, 9))

    def test_an_order_to_plan_looks_different(self):
        """Dashed, as a draft, where Odoo's form has the button Plan."""
        arch = etree.fromstring(
            self.env.ref("pan_mrp_timeline.mrp_production_gantt").arch
        )
        planned, loose, draft = self.order(), self.order(plan=False), self.order()
        draft = draft.copy()
        self.bom.operation_ids.unlink()
        simple = self.order(plan=False)
        looks = [
            bool(
                safe_eval(
                    arch.get("dashed"),
                    {"state": order.state, "pan_to_plan": order.pan_to_plan},
                )
            )
            for order in (planned, loose, draft, simple)
        ]
        self.assertEqual(looks, [False, True, True, False])

    def test_moving_an_order_with_a_backorder(self):
        """What is made stays where it was made; the rest is moved, and its work orders with it."""
        order = self.order()
        order.button_unplan()
        order.write({"product_qty": 3})
        order.button_plan()
        order.qty_producing = 1
        order._set_qty_producing()
        action = order.button_mark_done()
        wizard = Form(
            self.env[action["res_model"]].with_context(**action["context"])
        ).save()
        wizard.action_backorder()
        rest = order.production_group_id.production_ids - order
        self.assertEqual((order.state, rest.product_qty), ("done", 2))
        made = (order.date_start, order.date_finished)
        self.assertTrue(order.pan_is_fixed)
        self.assertFalse(rest.pan_is_fixed)
        if not rest.is_planned:
            rest.button_plan()
        rest.with_user(self.user).pan_gantt_write(
            {
                "date_start": "2030-01-15 08:00:00",
                "date_finished": "2030-01-15 12:00:00",
            },
            {},
        )
        open_ones = rest.workorder_ids.filtered(lambda one: one.state != "cancel")
        self.assertTrue(rest.is_planned)
        self.assertEqual(rest.date_start, datetime(2030, 1, 15, 8))
        self.assertEqual(rest.date_start, min(open_ones.mapped("date_start")))
        self.assertEqual(rest.date_finished, max(open_ones.mapped("date_finished")))
        self.assertEqual(rest.move_finished_ids.date, rest.date_finished)
        self.assertEqual((order.date_start, order.date_finished), made)
        # And a work order of it.
        last = open_ones[-1]
        last.pan_gantt_write(
            {
                "date_start": "2030-01-17 08:00:00",
                "date_finished": "2030-01-17 12:00:00",
            },
            {},
        )
        self.assertEqual(rest.date_finished, last.date_finished)
        self.assertEqual((order.date_start, order.date_finished), made)

    def test_over_the_change_of_the_clock(self):
        """Eight in the morning is eight in the morning, in March and in October, and a night in between is no work."""
        calendar = self.saw.resource_calendar_id
        calendar.tz = "Europe/Amsterdam"
        for center in (self.saw, self.paint):
            center.resource_id.tz = "Europe/Amsterdam"
        for friday, before, monday, after in (
            ("2030-03-29", 1, "2030-04-01", 2),
            ("2030-10-25", 2, "2030-10-28", 1),
        ):
            order = self.order(f"{friday} {8 - before:02}:00:00")
            cut, coat = order.workorder_ids
            self.assertEqual(str(cut.date_start), f"{friday} {8 - before:02}:00:00")
            # The two hours of Coat start at 16:00 on Friday: one is left for Monday.
            coat.pan_gantt_write(
                {
                    "date_start": f"{friday} {16 - before:02}:00:00",
                    "date_finished": f"{friday} {18 - before:02}:00:00",
                },
                {},
            )
            self.assertEqual(str(coat.date_finished), f"{monday} {9 - after:02}:00:00")
            self.assertEqual(order.date_finished, coat.date_finished)
            order.pan_gantt_write(
                {
                    "date_start": f"{monday} {8 - after:02}:00:00",
                    "date_finished": f"{monday} {12 - after:02}:00:00",
                },
                {},
            )
            self.assertEqual(str(cut.date_start), f"{monday} {8 - after:02}:00:00")
            self.assertEqual(str(coat.date_start), f"{monday} {10 - after:02}:00:00")

    def test_an_order_that_has_started_stays(self):
        order = self.order()
        self.assertFalse(order.pan_is_fixed)
        order.workorder_ids[0].button_start()
        self.assertTrue(order.pan_is_fixed)

    # ------------------------------------------------------------------------------------------ rights, views

    @mute_logger("odoo.addons.base.models.ir_model", "odoo.addons.base.models.ir_rule")
    def test_rights_are_those_of_odoo(self):
        order = self.order()
        employee = new_test_user(self.env, "timeline_nobody", groups="base.group_user")
        company = self.env["res.company"].create({"name": "Other"})
        other = new_test_user(
            self.env,
            "timeline_other",
            groups="mrp.group_mrp_user",
            company_id=company.id,
            company_ids=[Command.set(company.ids)],
        )
        with self.assertRaises(AccessError):
            self.load(user=employee)
        for record in (order, order.workorder_ids[0]):
            for user in (employee, other):
                with self.assertRaises(AccessError):
                    record.with_user(user).pan_gantt_write(
                        {"date_start": "2030-01-09 08:00:00"}, {}
                    )
        self.assertFalse(
            {record["id"] for record in self.load(user=other)["records"]}
            & set(order.workorder_ids.ids)
        )
        rows = {row["id"] for row in self.load(user=other)["rows"]}
        self.assertFalse(rows & {self.saw.id, self.paint.id})

    def test_the_timeline_is_where_the_other_views_are(self):
        for action, first in (
            ("mrp.mrp_production_action", "list"),
            ("mrp.mrp_workorder_todo", "list"),
            ("mrp.action_mrp_workorder_workcenter", "list"),
            ("mrp.action_mrp_workorder_production", "list"),
        ):
            views = self.env.ref(action).views
            # Nothing on Odoo's own action that stays after this module is gone.
            self.assertNotIn("pan_gantt", self.env.ref(action).view_mode)
            modes = [mode for __, mode in views]
            self.assertEqual(modes[0], first)
            self.assertEqual(modes.index("pan_gantt"), modes.index("calendar") + 1)
        tree = self.env.ref("mrp.mrp_production_workorder_tree_view")
        self.assertEqual(self.env.ref("mrp.mrp_workorder_todo").views[0][0], tree.id)
