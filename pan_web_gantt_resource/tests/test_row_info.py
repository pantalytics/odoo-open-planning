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
