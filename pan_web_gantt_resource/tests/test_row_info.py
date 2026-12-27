# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime, timedelta

from odoo.tests import TransactionCase, new_test_user, tagged

START, STOP = datetime(2030, 1, 6, 23), datetime(2030, 1, 13, 23)
WEEKEND = (datetime(2030, 1, 11, 23), datetime(2030, 1, 13, 23), False)


@tagged("post_install", "-at_install")
class TestRowInfo(TransactionCase):
    """A week in January, in Amsterdam."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.tz = "Europe/Amsterdam"
        cls.calendar = cls.env["resource.calendar"].create(
            {"name": "40 hours", "tz": "Europe/Amsterdam"}
        )
        cls.env.company.resource_calendar_id = cls.calendar
        cls.resource = cls.env["resource.resource"].create(
            {
                "name": "Ann",
                "calendar_id": cls.calendar.id,
                "tz": "Europe/Amsterdam",
            }
        )

    def leave(self, resource=None, **values):
        return self.env["resource.calendar.leaves"].create(
            {
                "name": "Surgery",
                "resource_id": resource and resource.id,
                "calendar_id": self.calendar.id,
                "date_from": "2030-01-08 07:00:00",
                "date_to": "2030-01-08 16:00:00",
                **values,
            }
        )

    def info(self, start=START, stop=STOP):
        return self.resource._pan_get_row_info(start, stop)[self.resource.id]

    def test_a_week(self):
        self.assertEqual(self.info(), {"capacity": 40, "unavailable": [WEEKEND]})

    def test_time_off_without_and_a_closing_day_with_its_name(self):
        leave = self.leave(self.resource)
        day = (datetime(2030, 1, 7, 23), datetime(2030, 1, 8, 23))
        self.assertEqual(
            self.info(),
            {"capacity": 32, "unavailable": [WEEKEND, (*day, "Time Off")]},
        )
        leave.resource_id = False
        self.assertEqual(self.info()["unavailable"], [WEEKEND, (*day, "Surgery")])

    def make_flexible(self, **values):
        self.calendar.write(
            {
                "schedule_type": "flexible",
                "hours_per_week": 40,
                "hours_per_day": 8,
                **values,
            }
        )

    def test_flexible_hours_have_those_of_the_contract(self):
        """As much as a colleague with fixed hours; nothing is grey but a day off."""
        month = (datetime(2029, 12, 31, 23), datetime(2030, 1, 31, 23))
        fixed = self.info(*month)["capacity"]
        self.make_flexible()
        self.assertEqual(self.info(), {"capacity": 40, "unavailable": []})
        self.assertEqual(self.info(*month)["capacity"], fixed)
        tuesday = (datetime(2030, 1, 7, 23), datetime(2030, 1, 8, 23))
        saturday = (datetime(2030, 1, 11, 23), datetime(2030, 1, 12, 23))
        self.assertEqual(self.info(*tuesday), {"capacity": 8, "unavailable": []})
        self.assertEqual(self.info(*saturday)["capacity"], 8, "any day will do")
        self.leave(self.resource, date_to="2030-01-08 15:00:00")
        self.assertEqual(
            self.info(), {"capacity": 32, "unavailable": [(*tuesday, "Time Off")]}
        )
        self.assertEqual(self.info(*tuesday)["capacity"], 0)
        self.leave(
            self.resource,
            date_from="2030-01-07 07:00:00",
            date_to="2030-01-13 15:00:00",
        )
        self.assertEqual(self.info()["capacity"], 0, "never less than nothing")

    def test_flexible_hours_of_a_part_timer(self):
        self.make_flexible(hours_per_week=20)
        self.assertEqual(self.info()["capacity"], 20)
        self.leave(
            self.resource,
            date_from="2030-01-11 07:00:00",
            date_to="2030-01-11 11:00:00",
        )
        info = self.info()
        self.assertEqual(info["capacity"], 16)
        morning = (datetime(2030, 1, 10, 23), datetime(2030, 1, 11, 11), "Time Off")
        self.assertEqual(info["unavailable"], [morning])

    def test_without_a_calendar(self):
        """No contract to count against, and never closed but on a day off."""
        self.resource.calendar_id = False
        self.assertEqual(self.info(), {"unavailable": []})
        self.leave(self.resource, calendar_id=False)
        day = (datetime(2030, 1, 7, 23), datetime(2030, 1, 8, 23), "Time Off")
        self.assertEqual(self.info(), {"unavailable": [day]})

    def test_the_hours_of_some_days_without_fixed_ones(self):
        """From Wednesday 9:00 to Friday 17:00 three days, and of two weeks what the contract says."""
        start, stop = datetime(2030, 1, 9, 8), datetime(2030, 1, 11, 16)
        self.make_flexible()
        self.assertEqual(self.resource._pan_get_flexible_hours(start, stop), 24)
        weeks = self.resource._pan_get_flexible_hours(START, STOP + timedelta(days=7))
        self.assertEqual(weeks, 80)
        self.resource.calendar_id = False
        self.assertEqual(self.resource._pan_get_flexible_hours(start, stop), 24)

    def test_only_what_is_for_everybody(self):
        self.leave(self.resource)
        self.leave(name="Closed for stock count")
        leaves = self.resource._pan_get_leaves(START, STOP, own=False)
        self.assertEqual(
            [reason for *__, reason in leaves[self.resource.id]],
            ["Closed for stock count"],
        )

    def test_the_end_of_more_than_a_day_of_work(self):
        """Tuesday at 9:00, by the clock of who works; what fits in a day, or never ends, has none."""
        start = datetime(2030, 1, 8, 8)
        self.assertFalse(self.resource._pan_get_end(start, 8, whole_day=True))
        for amount, whole_day, end in (
            (16, True, datetime(2030, 1, 9, 16)),
            (16, False, datetime(2030, 1, 10, 16)),
            (400, True, datetime(2030, 3, 18, 16)),
        ):
            self.assertEqual(
                self.resource._pan_get_end(start, amount, whole_day=whole_day), end
            )
        self.leave(self.resource, date_to="2036-01-08 16:00:00")
        self.assertFalse(self.resource._pan_get_end(start, 16, whole_day=True))

    def test_nothing_for_a_year(self):
        self.assertEqual(
            self.resource._pan_get_row_info(START, START + timedelta(days=365)), {}
        )

    def test_a_user_by_the_resource_or_by_the_company(self):
        ann = new_test_user(self.env, "row_info_ann")
        bob = new_test_user(self.env, "row_info_bob")
        self.resource.user_id = ann
        self.leave(self.resource)
        info = (ann | bob)._pan_get_user_row_info(START, STOP)
        self.assertEqual(info[ann.id]["capacity"], 32)
        self.assertEqual(info[bob.id], {"capacity": 40, "unavailable": [WEEKEND]})
