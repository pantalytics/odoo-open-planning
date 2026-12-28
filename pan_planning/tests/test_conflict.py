# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.tests import tagged

from .common import PlanningCase


@tagged("post_install", "-at_install")
class TestConflict(PlanningCase):
    def flags(self, shift):
        shift.invalidate_recordset()
        names = (
            "is_double_booked",
            "is_on_leave",
            "is_outside_hours",
            "is_over_contract",
        )
        return [name for name in names if shift[name]]

    def test_two_shifts_at_once(self):
        first = self.shift(self.ann, "2030-01-07 08:00", "12:00")
        second = self.shift(self.ann, "2030-01-07 11:00", "15:00")
        after = self.shift(self.ann, "2030-01-07 15:00", "17:00")
        bobs = self.shift(self.bob, "2030-01-07 08:00", "12:00")
        self.assertEqual(self.flags(first), ["is_double_booked"])
        self.assertEqual(self.flags(second), ["is_double_booked"])
        self.assertEqual(
            self.flags(after), [], "one that starts when another ends is fine"
        )
        self.assertEqual(self.flags(bobs), [])
        self.assertEqual(first.conflict, "Double Booked")

    def test_halves_fit_together(self):
        halves = [
            self.shift(self.ann, "2030-01-07 08:00", "12:00", allocated_percentage=50)
            for __ in range(2)
        ]
        self.assertEqual([self.flags(shift) for shift in halves], [[], []])
        third = self.shift(
            self.ann, "2030-01-07 09:00", "10:00", allocated_percentage=10
        )
        self.assertEqual(self.flags(third), ["is_double_booked"])
        self.assertEqual(self.flags(halves[0]), ["is_double_booked"])

    def test_two_short_ones_beside_a_long_one(self):
        """Each of them overlaps the long one, never together: no more than 100% at any moment."""
        long = self.shift(
            self.ann, "2030-01-07 08:00", "17:00", allocated_percentage=50
        )
        short = [
            self.shift(self.ann, "2030-01-07 08:00", "10:00", allocated_percentage=50),
            self.shift(self.ann, "2030-01-07 10:00", "12:00", allocated_percentage=50),
        ]
        self.assertEqual([self.flags(shift) for shift in [long, *short]], [[], [], []])

    def test_time_off_and_closing_days(self):
        shift = self.shift(self.ann, "2030-01-07 08:00", "17:00")
        self.assertEqual(self.flags(shift), [])
        self.leave(self.ann, "2030-01-07 13:00", "2030-01-07 17:00")
        self.assertEqual(self.flags(shift), ["is_on_leave"])
        self.assertEqual(shift.conflict, "Time Off", "and not what for")
        bobs = self.shift(self.bob, "2030-01-08 08:00", "17:00")
        self.leave(None, "2030-01-08 00:00", "2030-01-08 23:59", name="Fair")
        bobs.invalidate_recordset()
        self.assertEqual(bobs.conflict, "Fair")

    def test_outside_working_hours_is_no_conflict(self):
        evening = self.shift(self.ann, "2030-01-07 16:00", "20:00")
        weekend = self.shift(self.ann, "2030-01-12 08:00", "12:00")
        lunch = self.shift(self.ann, "2030-01-08 08:00", "17:00")
        self.assertEqual(self.flags(evening), ["is_outside_hours"])
        self.assertEqual(self.flags(weekend), ["is_outside_hours"])
        self.assertEqual(self.flags(lunch), [])
        self.assertFalse(evening.has_conflict)

    def test_working_hours_are_those_of_the_person(self):
        """In New York it is 8:00 when it is 14:00 in Amsterdam."""
        york = self.make_person("York", tz="America/New_York")
        york.write(
            {
                "tz": "America/New_York",
                "calendar_id": self.calendar.copy({"tz": "America/New_York"}).id,
            }
        )
        shift = self.Shift.create(
            {
                "resource_id": york.id,
                "start": self.at("2030-01-07 08:00", "America/New_York"),
                "stop": self.at("2030-01-07 17:00", "America/New_York"),
            }
        )
        self.assertEqual(self.flags(shift), [])
        early = self.shift(york, "2030-01-08 08:00", "12:00")
        self.assertEqual(self.flags(early), ["is_outside_hours"])

    def test_more_than_the_contract(self):
        week = [
            self.shift(self.ann, f"2030-01-{day:02} 08:00", "17:00")
            for day in range(7, 12)
        ]
        self.assertEqual(self.flags(week[0]), [])
        extra = self.shift(self.ann, "2030-01-12 08:00", "10:00")
        self.assertEqual(self.flags(week[0]), ["is_over_contract"])
        self.assertEqual(week[0].conflict, "42.0 of 40.0 hours")
        next_week = self.shift(self.ann, "2030-01-14 08:00", "17:00")
        self.assertEqual(self.flags(next_week), [])
        extra.unlink()
        self.assertEqual(self.flags(week[0]), [])

    def test_a_night_from_sunday_counts_in_its_week(self):
        for day in range(7, 12):
            self.shift(self.ann, f"2030-01-{day:02} 08:00", "17:00")
        night = self.shift(self.ann, "2030-01-13 22:00", "2030-01-14 06:00")
        self.assertIn("is_over_contract", self.flags(night))

    def test_the_week_is_that_of_the_person_not_of_utc(self):
        """Sunday evening in New York is Monday in UTC, and Monday morning in Tokyo is Sunday."""
        for name, tz, day, clock in (
            ("York", "America/New_York", 13, ("20:00", "22:00")),
            ("Toki", "Asia/Tokyo", 7, ("06:00", "08:00")),
        ):
            with self.subTest(tz):
                person = self.make_person(name, tz=tz)
                person.write(
                    {"tz": tz, "calendar_id": self.calendar.copy({"tz": tz}).id}
                )

                def make(day, start, stop, person=person, tz=tz):
                    return self.Shift.create(
                        {
                            "resource_id": person.id,
                            "start": self.at(f"2030-01-{day:02} {start}", tz),
                            "stop": self.at(f"2030-01-{day:02} {stop}", tz),
                        }
                    )

                for each in range(7, 12):
                    make(each, "08:00", "17:00")
                extra = make(day, *clock)
                next_week = make(14, "08:00", "17:00")
                # Alone, as in a form: the rest of the week has to be looked up.
                self.assertIn("is_over_contract", self.flags(extra))
                self.assertNotIn("is_over_contract", self.flags(next_week))

    def test_a_machine_has_no_contract(self):
        machine = self.env["resource.resource"].create(
            {
                "name": "Lathe",
                "resource_type": "material",
                "company_id": self.company.id,
                "calendar_id": self.calendar.id,
            }
        )
        shifts = [
            self.shift(machine, f"2030-01-{day:02} 08:00", "17:00")
            for day in range(7, 13)
        ]
        self.assertNotIn("is_over_contract", self.flags(shifts[0]))

    def test_a_form_shows_it_before_it_is_saved(self):
        self.shift(self.ann, "2030-01-07 08:00", "12:00")
        draft = self.Shift.new(
            {
                "resource_id": self.ann.id,
                "start": self.at("2030-01-07 09:00"),
                "stop": self.at("2030-01-07 10:00"),
            }
        )
        self.assertTrue(draft.is_double_booked)

    def test_filter(self):
        first = self.shift(self.ann, "2030-01-07 08:00", "12:00")
        second = self.shift(self.ann, "2030-01-07 11:00", "15:00")
        fine = self.shift(self.bob, "2030-01-07 08:00", "12:00")
        here = [("company_id", "=", self.company.id)]
        self.assertEqual(
            self.Shift.search([*here, ("has_conflict", "=", True)]), first | second
        )
        self.assertEqual(self.Shift.search([*here, ("has_conflict", "=", False)]), fine)
        elsewhere = self.Shift.with_context(
            pan_gantt_start="2030-02-01 00:00:00", pan_gantt_stop="2030-02-08 00:00:00"
        )
        self.assertFalse(
            elsewhere.search([*here, ("is_double_booked", "=", True)]),
            "only the period on the screen",
        )

    def test_never_blocks(self):
        self.leave(self.ann, "2030-01-07 00:00", "2030-01-08 00:00")
        shifts = self.shift(self.ann, "2030-01-07 08:00", "17:00") | self.shift(
            self.ann, "2030-01-07 08:00", "17:00"
        )
        shifts._publish()
        self.assertEqual(shifts.mapped("state"), ["published"] * 2)
