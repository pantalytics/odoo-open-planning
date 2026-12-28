# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError
from odoo.tests import tagged

from .test_sale import SaleCase


@tagged("post_install", "-at_install")
class TestSaleAutoPlan(SaleCase):
    """Bob works in the kitchen, and catering is sold for it. Today is Wednesday 2 January."""

    def plan(self, line, *args, **kwargs):
        result = line.with_user(self.planner)._pan_auto_plan(*args, **kwargs)
        return result["shifts"].sorted("start"), result["left"]

    def assertShifts(self, shifts, *expected):
        self.assertEqual(
            [
                (shift.resource_id.name, shift.start, shift.stop, shift.allocated_hours)
                for shift in shifts
            ],
            [
                (name, self.at(f"{day} {start}"), self.at(f"{day} {stop}"), hours)
                for name, day, start, stop, hours in expected
            ],
        )

    def test_from_the_next_working_day(self):
        line = self.order(20)
        shifts, left = self.plan(line)
        self.assertShifts(
            shifts,
            ("Bob", "2030-01-03", "08:00", "17:00", 8),
            ("Bob", "2030-01-04", "08:00", "17:00", 8),
            ("Bob", "2030-01-07", "08:00", "12:00", 4),
        )
        self.assertFalse(left)
        self.assertEqual(shifts.role_id, self.kitchen)
        self.assertEqual(set(shifts.mapped("state")), {"draft"})
        self.assertFalse(shifts.filtered("conflict"))
        self.assertFalse(self.to_plan())
        self.assertFalse(self.plan(line)[0], "a second time")

    def test_from_the_delivery_date(self):
        line = self.order(5)
        line.order_id.commitment_date = self.at("2030-01-10 15:00")
        shifts, __ = self.plan(line)
        self.assertShifts(shifts, ("Bob", "2030-01-10", "08:00", "14:00", 5))

    def test_around_what_is_there(self):
        """A morning that is taken, a day off, a closing day and the hours of the contract."""
        self.shift(self.bob, "2030-01-03 08:00", "12:30")
        self.leave(self.bob, "2030-01-04 08:00", "2030-01-04 17:00")
        self.leave(None, "2030-01-07 00:00", "2030-01-08 00:00")
        self.calendar.hours_per_week = 20
        shifts, __ = self.plan(self.order(32))
        self.assertShifts(
            shifts,
            ("Bob", "2030-01-03", "13:00", "17:00", 4),
            ("Bob", "2030-01-08", "08:00", "17:00", 8),
            ("Bob", "2030-01-09", "08:00", "17:00", 8),
            ("Bob", "2030-01-10", "08:00", "12:00", 4),
            ("Bob", "2030-01-14", "08:00", "17:00", 8),
        )
        self.assertFalse(shifts.filtered("has_conflict"))

    def test_one_person_who_is_ready_first(self):
        """And of two lines at once the second goes to the other one."""
        self.make_person("Cas", self.kitchen)
        self.leave(self.bob, "2030-01-04 08:00", "2030-01-04 17:00")
        lines = self.order(16) | self.order(16)
        shifts, __ = self.plan(lines)
        first, second = (
            shifts.filtered(lambda shift, line=line: shift.sale_line_id == line)
            for line in lines
        )
        self.assertEqual(first.resource_id.name, "Cas")
        self.assertEqual(second.resource_id.name, "Bob")
        self.assertEqual(second[-1].start, self.at("2030-01-07 08:00"))

    def test_more_than_one_person_can_do(self):
        """Ninety days ahead, and then the next person."""
        self.calendar.hours_per_week = 8
        self.make_person("Cas", self.kitchen)
        shifts, left = self.plan(self.order(160))
        self.assertEqual(shifts.resource_id.mapped("name"), ["Bob", "Cas"])
        self.assertFalse(left)
        line = self.order(500)
        shifts, left = self.plan(line)
        self.assertEqual(
            left[line][0], 500 - sum(shifts.mapped("allocated_hours")), "hours"
        )
        self.assertEqual(left[line][1], "More Than the Contract")
        self.assertLessEqual(max(shifts.mapped("stop")), self.at("2030-04-04 00:00"))

    def test_hours_that_are_no_whole_minutes(self):
        line = self.order(2.34)
        shifts, __ = self.plan(line)
        self.assertEqual(shifts.stop.second, 0)
        self.assertFalse(self.to_plan())

    def test_over_the_change_of_the_clock(self):
        line = self.order(16)
        line.order_id.commitment_date = self.at("2030-03-29 12:00")
        shifts, __ = self.plan(line)
        self.assertShifts(
            shifts,
            ("Bob", "2030-03-29", "08:00", "17:00", 8),
            ("Bob", "2030-04-01", "08:00", "17:00", 8),
        )

    def test_a_product_without_a_role(self):
        self.service.pan_planning_role_id = False
        line = self.order(8)
        shifts, left = self.plan(line)
        self.assertFalse(shifts)
        self.assertEqual(left, {line: (8, "No Role")})
        self.assertEqual(
            line.with_user(self.planner).action_pan_auto_plan()["params"]["message"],
            f"Nothing planned. Order lines left: 1 (No Role: {self.service.name}).",
        )

    def test_not_for_a_quotation(self):
        shifts, left = self.plan(self.order(8, confirm=False))
        self.assertFalse(shifts)
        self.assertFalse(left)

    # ---------------------------------------------------------------------------------------- a rented period

    def rooms(self, count):
        return self.env["resource.resource"].create(
            [
                {
                    "name": f"Room {number}",
                    "resource_type": "material",
                    "company_id": self.company.id,
                    "calendar_id": False,
                    "pan_role_ids": [(4, self.kitchen.id)],
                }
                for number in range(1, count + 1)
            ]
        )

    def test_exactly_a_period(self):
        """Two of three rooms from Friday evening to Monday morning, and one of them is in repair."""
        self.bob.pan_role_ids = False
        rooms = self.rooms(3)
        self.leave(rooms[0], "2030-01-12 08:00", "2030-01-12 17:00", calendar_id=False)
        period = self.at("2030-01-11 20:00"), self.at("2030-01-14 09:00")
        line = self.order(2, "uom.product_uom_unit")
        shifts, left = self.plan(line, *period)
        self.assertEqual(shifts.resource_id, rooms[1:])
        self.assertEqual({(s.start, s.stop) for s in shifts}, {period})
        self.assertFalse(left)
        self.assertFalse(self.plan(line, *period)[0], "a second time")
        other = self.order(2, "uom.product_uom_unit")
        shifts, left = self.plan(other, *period)
        self.assertFalse(shifts)
        self.assertEqual(left, {other: (2, "Nobody Free")})

    def test_a_room_with_the_hours_of_the_company(self):
        """Odoo gives a new material the calendar of the company; a guest is there at night too."""
        self.bob.pan_role_ids = False
        room = self.rooms(1)
        room.calendar_id = self.calendar
        period = self.at("2030-01-10 20:00"), self.at("2030-01-11 09:00")
        line = self.order(1, "uom.product_uom_unit")
        shifts, left = self.plan(line, *period)
        self.assertEqual((shifts.resource_id, left), (room, {}))
        self.assertFalse(self.plan(line, *period)[0], "a second time")
        other = self.order(1, "uom.product_uom_unit")
        self.assertEqual(self.plan(other, *period)[1], {other: (1, "Nobody Free")})

    def test_what_fits_of_a_period(self):
        self.bob.pan_role_ids = False
        self.rooms(1)
        self.leave(None, "2030-01-08 00:00", "2030-01-09 00:00", calendar_id=False)
        period = self.at("2030-01-07 10:00"), self.at("2030-01-10 10:00")
        line = self.order(3, "uom.product_uom_unit")
        shifts, left = self.plan(line, *period)
        self.assertEqual(len(shifts), 1, "a closing day does not send a room home")
        self.assertEqual(left, {line: (2, "Nobody Free")})

    def test_a_split_shift_is_one_unit(self):
        """Two rooms are asked for, one is there in two parts: the second room is still to be found."""
        self.bob.pan_role_ids = False
        rooms = self.rooms(3)
        start, half, stop = (
            self.at(f"2030-01-07 {hour}:00") for hour in ("08", "12", "17")
        )
        line = self.order(2, "uom.product_uom_unit")
        first, __ = self.plan(line, start, stop, units=1)
        first._pan_gantt_split({"stop": half}, {"start": half, "stop": stop})
        shifts, left = self.plan(line, start, stop, among={line: rooms[0]})
        self.assertFalse(shifts)
        self.assertEqual(left, {line: (1, "Nobody Free")})
        shifts, left = self.plan(line, start, stop)
        self.assertEqual((shifts.resource_id, left), (rooms[1], {}))
        shifts._pan_gantt_split(
            {"stop": self.at("2030-01-07 10:00")},
            {"start": self.at("2030-01-07 09:45"), "stop": stop},
        )
        self.assertFalse(self.plan(line, start, stop)[0], "both in two parts")
        shifts, __ = self.plan(line, start, stop, units=3)
        self.assertEqual(shifts.resource_id, rooms[2])

    def test_only_some_may_be_chosen(self):
        """A rental knows that a room is still being cleaned."""
        self.bob.pan_role_ids = False
        rooms = self.rooms(3)
        period = self.at("2030-01-11 20:00"), self.at("2030-01-14 09:00")
        line, other = (self.order(2, "uom.product_uom_unit") for __ in range(2))
        shifts, left = self.plan(line, *period, among={line: rooms[2]})
        self.assertEqual(shifts.resource_id, rooms[2])
        self.assertEqual(left, {line: (1, "Nobody Free")})
        shifts, left = self.plan(other, *period, among={line: rooms[2]})
        self.assertEqual((shifts.resource_id, left), (rooms[:2], {}))

    def test_a_person_for_a_period(self):
        """Hours are of one person, who has to work then."""
        line = self.order(8)
        evening = self.at("2030-01-07 18:00"), self.at("2030-01-07 22:00")
        shifts, left = self.plan(line, *evening)
        self.assertFalse(shifts)
        self.assertEqual(left, {line: (1, "Outside Working Hours")})
        day = self.at("2030-01-07 08:00"), self.at("2030-01-07 17:00")
        shifts, left = self.plan(line, *day)
        self.assertEqual((shifts.resource_id, left), (self.bob, {}))
        order = self.order(8).order_id.with_user(self.planner)
        self.assertEqual(
            order._pan_auto_plan(*day, units=2)["left"],
            {order.order_line: (2, "Nobody Free")},
        )

    # ------------------------------------------------------------------------------------------- the buttons

    def test_buttons(self):
        line = self.order(8)
        order = line.order_id.with_user(self.planner)
        self.assertEqual(order.pan_to_plan_hours, 8)
        params = order.action_pan_auto_plan()["params"]
        self.assertEqual(params["message"], "Shifts planned: 1.")
        self.assertEqual(order.pan_to_plan_hours, 0)
        self.assertEqual(order.pan_planned_hours, 8)
        self.Shift.action_undo_auto_plan(params["undo"])
        self.assertEqual(self.to_plan(), line)
        self.assertFalse(self.Shift.search([("sale_order_id", "=", order.id)]))
        self.bob.pan_role_ids = False
        params = self.to_plan().action_pan_auto_plan()["params"]
        self.assertEqual(
            params["message"],
            "Nothing planned. Order lines left: 1 (Nobody With This Role: 1).",
        )

    def test_only_planners(self):
        line = self.order(8)
        seller = self.make_user("seller", "sales_team.group_sale_salesman_all_leads")
        for records in (line, line.order_id):
            with self.assertRaises(AccessError):
                records.with_user(seller).action_pan_auto_plan()
        self.planner.group_ids -= self.env.ref(
            "sales_team.group_sale_salesman_all_leads"
        )
        self.planner.group_ids -= self.env.ref("sales_team.group_sale_salesman")
        with self.assertRaises(AccessError):
            line.with_user(self.planner).action_pan_auto_plan()
        self.assertEqual(self.timeline(), "Nothing planned.")
        self.assertFalse(line.pan_planned_hours)

    def timeline(self, first="2030-01-07", last="2030-01-14", domain=()):
        context = {
            "pan_gantt_scale": "week",
            "pan_gantt_start": str(self.at(f"{first} 00:00")),
            "pan_gantt_stop": str(self.at(f"{last} 00:00")),
            "pan_gantt_domain": list(domain),
        }
        action = self.Shift.with_context(**context).action_auto_plan()
        self.env.invalidate_all()
        return action["params"]["message"]

    def test_on_the_timeline(self):
        """Open shifts, and what was sold for that week: with a date in it, or without one."""
        now, later, long = self.order(8), self.order(8), self.order(60)
        later.order_id.commitment_date = self.at("2030-01-17 12:00")
        shift = self.shift(None, "2030-01-08 08:00", "17:00", role_id=self.kitchen.id)
        message = self.timeline()
        self.assertEqual(shift.resource_id, self.bob)
        planned = [line.pan_planned_hours for line in (now, later, long)]
        self.assertEqual(planned, [8, 0, 24])
        self.assertEqual(
            message,
            "Shifts planned: 5. Order lines left: 1 (Nobody Free: 1).",
        )
        shifts = self.Shift.search([("sale_order_id", "=", now.order_id.id)])
        self.assertShifts(shifts, ("Bob", "2030-01-07", "08:00", "17:00", 8))

    def test_the_filter_of_the_timeline(self):
        line = self.order(8)
        for domain in (
            [("role_id", "=", self.bar.id)],
            [("resource_id", "!=", False)],
            [("state", "=", "published")],
        ):
            self.assertEqual(self.timeline(domain=domain), "Nothing planned.")
        domain = [("role_id", "=", self.kitchen.id), ("resource_id", "=", False)]
        self.assertEqual(self.timeline(domain=domain), "Shifts planned: 1.")
        self.assertEqual(line.pan_planned_hours, 8)
        other = self.order(8)
        domain = [("resource_id", "=", self.ann.id)]
        self.assertEqual(self.timeline(domain=domain), "Shifts planned: 1.")
        self.assertEqual(other.pan_planned_hours, 8, "as an open shift would be there")
