# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo.exceptions import AccessError
from odoo.tests import tagged

from ..availability import BUSY, FLEXIBLE, OUTSIDE, OVER, Availability
from .common import PlanningCase


@tagged("post_install", "-at_install")
class TestAutoPlan(PlanningCase):
    """Ann works at the bar, Bob in the kitchen, 8:00 to 17:00 on weekdays, 40 hours."""

    def open(self, start="2030-01-07 08:00", stop="17:00", role=None, **values):
        role = self.bar if role is None else role
        return self.shift(None, start, stop, role_id=role.id, **values)

    def plan(self, shifts):
        """The message of the button in the list."""
        action = shifts.action_auto_plan()
        self.assertEqual(action["tag"], "pan_planning.auto_plan")
        return action["params"]

    def timeline(self, first="2030-01-07", last="2030-01-14", domain=()):
        """The button on the timeline."""
        context = {
            "pan_gantt_scale": "week",
            "pan_gantt_start": str(self.at(f"{first} 00:00")),
            "pan_gantt_stop": str(self.at(f"{last} 00:00")),
            "pan_gantt_domain": list(domain),
        }
        return self.Shift.with_context(**context).action_auto_plan()["params"]

    def assertLeft(self, shift, reason):
        params = self.plan(shift)
        self.assertFalse(shift.resource_id)
        message = f"Nothing planned. Open shifts left: 1 ({reason}: 1)."
        if reason == "Outside Working Hours":
            message += " Change the shifts or the working hours."
        self.assertEqual(params["message"], message)
        self.assertNotIn("undo", params)

    def test_to_who_has_the_role(self):
        bar, kitchen = self.open(), self.open(role=self.kitchen)
        params = self.plan(bar | kitchen)
        self.assertEqual((bar.resource_id, kitchen.resource_id), (self.ann, self.bob))
        self.assertEqual((bar | kitchen).mapped("state"), ["draft", "draft"])
        self.assertEqual(params["message"], "Shifts planned: 2.")
        self.assertEqual(
            self.Shift.search(params["show"]["domain"]), bar | kitchen, "to look at"
        )
        self.assertFalse((bar | kitchen).filtered("conflict"))

    def test_with_a_filter_on_a_person(self):
        """The open shifts are on the screen then, so they are planned."""
        shift = self.open()
        params = self.timeline(domain=[("resource_id", "ilike", "bob")])
        self.assertEqual(shift.resource_id, self.ann)
        self.assertEqual(params["message"], "Shifts planned: 1.")
        other = self.open("2030-01-08 08:00")
        self.timeline(domain=[("role_id", "=", self.kitchen.id)])
        self.assertFalse(other.resource_id)

    def test_without_a_role(self):
        self.make_person("Cas")
        self.assertLeft(self.open(role=self.Shift.role_id), "No Role")
        self.ann.pan_role_ids = False
        self.assertLeft(self.open(), "Nobody With This Role")

    def test_a_default_role_goes_first(self):
        both = self.make_person("Cas", self.bar | self.kitchen)
        both.pan_default_role_id = self.kitchen
        self.shift(self.ann, "2030-01-08 08:00", "17:00")
        shift = self.open()
        self.plan(shift)
        self.assertEqual(shift.resource_id, self.ann, "Cas has less, but does kitchens")
        second = self.open()
        self.plan(second)
        self.assertEqual((second.resource_id, second.role_id), (both, self.bar))

    def test_not_twice_at_once(self):
        half = self.shift(
            self.ann, "2030-01-07 08:00", "17:00", allocated_percentage=50
        )
        self.assertLeft(self.open(), "Nobody Free")
        other_half = self.open(allocated_percentage=50)
        self.plan(other_half)
        self.assertEqual(other_half.resource_id, self.ann)
        half.unlink()
        self.assertLeft(self.open(), "Nobody Free")

    def test_a_shift_after_another_in_the_same_night(self):
        """8 to 12 and 13 to 17 are both possible, 11 to 13 is not then."""
        shifts = (
            self.open(stop="12:00")
            | self.open("2030-01-07 13:00")
            | self.open("2030-01-07 11:00", "13:00")
        )
        params = self.plan(shifts)
        self.assertEqual(shifts.mapped("resource_id"), self.ann)
        self.assertEqual(len(shifts.filtered("resource_id")), 2)
        self.assertIn("Nobody Free: 1", params["message"])

    def test_not_off(self):
        self.leave(self.ann, "2030-01-07 08:00", "2030-01-07 17:00")
        self.assertLeft(self.open(), "Time Off")
        self.leave(None, "2030-01-08 00:00", "2030-01-09 00:00")
        self.assertLeft(self.open("2030-01-08 08:00"), "Time Off")

    def test_within_working_hours(self):
        self.assertLeft(self.open("2030-01-07 17:00", "21:00"), "Outside Working Hours")
        self.assertLeft(self.open("2030-01-12 08:00"), "Outside Working Hours")

    def test_by_the_clock_of_the_person(self):
        self.ann.tz = "America/New_York"
        self.assertLeft(self.open(), "Outside Working Hours")
        shift = self.open("2030-01-07 14:00", "23:00")
        self.plan(shift)
        self.assertEqual(shift.resource_id, self.ann)

    def test_flexible_hours(self):
        """Nothing says when they work. A material without hours is always there."""
        flexible = self.calendar.copy({"flexible_hours": True})
        self.ann.employee_id.resource_calendar_id = flexible
        shift = self.open()
        self.assertLeft(shift, "Flexible Hours")
        van = self.env["resource.resource"].create(
            {
                "name": "Van",
                "resource_type": "material",
                "company_id": self.company.id,
                "calendar_id": False,
                "pan_role_ids": [(4, self.bar.id)],
            }
        )
        evening = self.open("2030-01-12 20:00", "23:00")
        self.plan(shift | evening)
        self.assertEqual((shift | evening).resource_id, van)

    def test_within_the_contract_period(self):
        self.ann.employee_id.write(
            {"contract_date_start": "2029-01-01", "contract_date_end": "2030-01-08"}
        )
        last, after = self.open("2030-01-08 08:00"), self.open("2030-01-09 08:00")
        long = self.open("2030-01-07 08:00", "2030-01-11 17:00")
        self.plan(last)
        self.assertEqual(last.resource_id, self.ann)
        self.assertLeft(after, "Outside Working Hours")
        last.unlink()
        self.assertLeft(long, "Outside Working Hours")

    def test_not_over_the_contract_hours(self):
        self.ann.employee_id.resource_calendar_id.hours_per_week = 20
        days = [self.open(f"2030-01-{day:02} 08:00") for day in (7, 8, 9, 14)]
        shifts = self.Shift.union(*days)
        self.plan(shifts)
        self.assertEqual(
            [bool(shift.resource_id) for shift in days], [True, True, False, True]
        )
        self.assertFalse(shifts.filtered("is_over_contract"))
        self.assertLeft(days[2], "More Than the Contract")

    def test_spread_over_people(self):
        cas = self.make_person("Cas", self.bar)
        self.shift(cas, "2030-01-09 08:00", "17:00")
        days = [self.open(f"2030-01-{day:02} 08:00") for day in (7, 8, 10, 11)]
        self.plan(self.Shift.union(*days))
        self.assertEqual(
            [shift.resource_id.name for shift in days], ["Ann", "Ann", "Cas", "Ann"]
        )

    def test_the_share_of_a_contract_counts(self):
        """Eight hours are half of a week of sixteen, and a fifth of one of forty."""
        cas = self.make_person("Cas", self.bar)
        cas.employee_id.resource_calendar_id = self.calendar.copy(
            {"hours_per_week": 16}
        )
        days = [self.open(f"2030-01-{day:02} 08:00") for day in (7, 8, 9, 10)]
        self.plan(self.Shift.union(*days))
        self.assertEqual(
            [shift.resource_id.name for shift in days], ["Ann", "Cas", "Ann", "Ann"]
        )

    def test_first_what_the_fewest_can_do(self):
        self.ann.pan_role_ids = self.bar | self.kitchen
        self.bob.active = False
        cas = self.make_person("Cas", self.bar)
        bar, kitchen = self.open(), self.open(role=self.kitchen)
        self.plan(bar | kitchen)
        self.assertEqual((bar.resource_id, kitchen.resource_id), (cas, self.ann))

    def test_own_company(self):
        other = self.env["res.company"].create({"name": "Other"})
        self.env["hr.employee"].create(
            {"name": "Zoe", "company_id": other.id}
        ).resource_id.pan_role_ids = self.kitchen
        self.bob.pan_role_ids = False
        self.assertLeft(self.open(role=self.kitchen), "Nobody With This Role")

    def test_what_started_stays(self):
        self.assertLeft(self.open("2030-01-02 08:00"), "Already Started")
        self.assertEqual(
            self.timeline("2029-12-31", "2030-01-07")["message"], "Nothing planned."
        )

    def test_on_the_timeline(self):
        """The period and the filter on the screen."""
        here, later = self.open(), self.open("2030-01-14 08:00")
        kitchen = self.open(role=self.kitchen)
        params = self.timeline(domain=[("role_id", "=", self.bar.id)])
        self.assertEqual(params["message"], "Shifts planned: 1.")
        self.assertEqual(here.resource_id, self.ann)
        self.assertFalse((later | kitchen).resource_id)
        self.assertFalse(self.Shift.action_auto_plan()["params"].get("undo"))
        self.assertFalse((later | kitchen).resource_id, "no period, no shifts")

    def test_a_published_one_is_changed(self):
        shift = self.open()
        shift._publish()
        self.assertTrue(self.seen(self.ann, shift).can_take)
        params = self.plan(shift)
        self.assertEqual((shift.state, shift.to_resend), ("published", True))
        row = self.seen(self.ann, shift)
        self.assertFalse(row.resource_id, "as it was sent")
        self.assertFalse(row.can_take)
        self.a_moment_later()
        with self.mails() as mails:
            shift._publish()
        self.assertEqual([mail.email_to for mail in mails], ["ann@example.com"])
        self.assertEqual(self.seen(self.ann, shift).resource_id, self.ann)
        self.undo(params, "Shifts undone: 0. Changed since, and kept: 1.")
        self.assertEqual(shift.resource_id, self.ann)

    def a_moment_later(self):
        """What is written from here on is of another request."""
        self.env.flush_all()
        self.env.cr._now = self.env.cr.now() + timedelta(seconds=1)
        self.addCleanup(setattr, self.env.cr, "_now", None)

    def undo(self, params, message):
        result = self.Shift.action_undo_auto_plan(params["undo"])
        self.assertEqual(result["message"], message)

    def test_undo(self):
        published, draft, moved = (
            self.open(f"2030-01-{day:02} 08:00") for day in (7, 8, 9)
        )
        published._publish()
        params = self.plan(published | draft | moved)
        self.a_moment_later()
        moved.note = "Bring the keys"
        self.undo(params, "Shifts undone: 2. Changed since, and kept: 1.")
        self.assertFalse((published | draft).resource_id)
        self.assertEqual((published | draft).role_id, self.bar)
        self.assertEqual(moved.resource_id, self.ann)
        self.assertFalse(published.to_resend, "as it was sent, so no news")

    def test_one_of_a_repeat(self):
        first = self.open(is_repeated=True, repeat_type="number", repeat_number=3)
        repeat = first.sudo().repeat_id
        second = repeat.shift_ids.sorted("start")[1].with_env(first.env)
        params = self.plan(second)
        self.assertEqual(repeat.shift_ids.resource_id, self.ann)
        self.assertEqual(len(repeat.shift_ids.filtered("resource_id")), 1)
        self.assertEqual(second.sudo().repeat_id, repeat)
        self.assertTrue(second.repeat_changed, "a later change leaves it alone")
        self.undo(params, "Shifts undone: 1.")
        self.assertFalse(second.resource_id)
        self.assertFalse(second.repeat_changed)

    def test_over_the_change_of_the_clock(self):
        """8:00 is 7:00 in UTC on the Friday, and 6:00 on the Monday."""
        days = [self.open(f"{day} 08:00") for day in ("2030-03-29", "2030-04-01")]
        self.plan(self.Shift.union(*days))
        self.assertEqual([shift.resource_id for shift in days], [self.ann] * 2)

    def test_every_reason_and_without_some_shifts(self):
        """For a module that asks about one resource."""
        self.calendar.hours_per_week = 8
        mine = self.shift(self.ann, "2030-01-07 08:00", "17:00")
        period = self.at("2030-01-07 08:00"), self.at("2030-01-07 19:00")
        availability = Availability(self.ann, *period)

        def ask(**values):
            return availability.get_refusals(self.ann, *period, **values)

        self.assertEqual(ask(), {OUTSIDE, BUSY, OVER})
        self.assertEqual(ask(without=mine.ids), {OUTSIDE, OVER}, "ten hours of eight")
        self.assertEqual(ask(without=mine.ids, percentage=50), {OUTSIDE})
        self.assertEqual(ask(), {OUTSIDE, BUSY, OVER}, "nothing was booked")
        day = mine.start, mine.stop
        self.assertEqual(
            availability.get_refusals(self.ann, *day, without=mine.ids), set()
        )
        self.ann.employee_id.resource_calendar_id = self.calendar.copy(
            {"flexible_hours": True}
        )
        refusals = Availability(self.ann, *day).get_refusals(self.ann, *day)
        self.assertLessEqual({FLEXIBLE, BUSY}, refusals)

    def test_only_planners(self):
        shift = self.open()
        for method, args in (
            ("action_auto_plan", ()),
            ("_auto_plan", ()),
            ("action_undo_auto_plan", ([],)),
        ):
            with self.assertRaises(AccessError):
                getattr(shift.with_user(self.ann.user_id), method)(*args)

    def test_no_query_per_shift(self):
        def queries(count):
            shifts = self.Shift.union(
                *(self.open("2030-01-07 08:00") for __ in range(count))
            )
            self.env.flush_all()
            self.env.invalidate_all()
            before = self.env.cr.sql_log_count
            self.plan(shifts)
            return self.env.cr.sql_log_count - before

        queries(1)
        self.assertLessEqual(queries(40), queries(2) + 5)
