# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.tests import tagged

from .common import PlanningCase

WEEK = {
    "start": "2030-01-06 23:00:00",
    "stop": "2030-01-13 23:00:00",
    "first_day": "2030-01-07",
    "last_day": "2030-01-13",
}


@tagged("post_install", "-at_install")
class TestGantt(PlanningCase):
    def load(self, user=None, domain=(), group_by="resource_id", period=WEEK):
        shifts = self.seen(user) if user else self.Shift
        return shifts.pan_gantt_load(
            list(domain), ["resource_id"], "start", "stop", [group_by], period
        )

    def names(self, **kwargs):
        rows = self.load(**kwargs)["rows"]
        return rows and [row["name"] for row in rows]

    def test_everybody_has_a_row(self):
        self.assertEqual(self.names(), ["Open Shifts", "Ann", "Bob"])
        self.assertLessEqual({"Bar", "Kitchen"}, set(self.names(group_by="role_id")))

    def test_a_filter_on_people_filters_the_rows(self):
        self.assertEqual(
            self.names(domain=[("resource_id", "ilike", "ann")]), ["Open Shifts", "Ann"]
        )
        self.assertEqual(
            self.names(domain=[("role_id", "=", self.kitchen.id)]),
            ["Open Shifts", "Bob"],
        )
        self.assertEqual(
            self.names(domain=[("resource_id.resource_type", "=", "material")]),
            ["Open Shifts"],
        )
        self.assertEqual(
            self.names(domain=[("state", "=", "draft")]), ["Open Shifts", "Ann", "Bob"]
        )

    def test_a_filter_on_people_leaves_the_open_shifts(self):
        """Or somebody makes one, does not see it, and makes it again. Every button takes what is on the screen."""
        values = {"start": "2030-01-07 08:00", "stop": "17:00"}
        ann, bob = (
            self.shift(person, *values.values()) for person in (self.ann, self.bob)
        )
        bar, kitchen = (
            self.shift(None, *values.values(), role_id=role.id)
            for role in (self.bar, self.kitchen)
        )
        opened = bar | kitchen
        only_ann = ("resource_id", "ilike", "ann")
        for domain, expected in (
            ([only_ann], ann | opened),
            ([("resource_id", "=", self.bob.id)], bob | opened),
            (["!", only_ann], bob | opened),
            ([("department_id.name", "ilike", "nothing")], opened),
            ([("resource_id.resource_type", "=", "material")], opened),
            ([only_ann, ("role_id", "=", self.bar.id)], ann | bar),
            ([only_ann, ("state", "=", "published")], self.Shift),
            ([("resource_id", "=", False)], opened),
            ([("resource_id", "!=", False)], ann | bob),
            ([("resource_id", "in", [False, self.ann.id])], ann | opened),
            ([], ann | bob | opened),
        ):
            with self.subTest(domain):
                if ("role_id", "=", self.bar.id) in domain:
                    ann.role_id = self.bar
                rows = self.load(domain=domain)
                self.assertEqual(
                    {row["id"] for row in rows["records"]}, set(expected.ids)
                )
                wizard = self.env["pan.planning.publish"].create(
                    {
                        "first_day": "2030-01-07",
                        "last_day": "2030-01-13",
                        "domain": domain,
                    }
                )
                self.assertEqual(wizard._get_shifts(), expected)
        context = {
            "pan_gantt_scale": "week",
            "pan_gantt_first_day": "2030-01-14",
            "pan_gantt_domain": [only_ann],
        }
        self.Shift.with_context(**context).action_copy_previous_week()
        copies = self.Shift.search([("copied_from_id", "!=", False)])
        self.assertEqual(copies.copied_from_id, ann | opened)

    def test_the_shifts_of_an_employee_are_only_theirs(self):
        ann = self.shift(self.ann, "2030-01-07 08:00", "17:00")
        self.shift(None, "2030-01-07 08:00", "17:00")
        action = self.ann.employee_id.action_pan_planning()
        found = self.load(domain=action["domain"])["records"]
        self.assertEqual([row["id"] for row in found], ann.ids)

    def test_capacity_and_closed_time(self):
        self.leave(self.ann, "2030-01-08 00:00", "2030-01-09 00:00")
        info = self.load()["info"]
        self.assertEqual(
            (info[self.ann.id]["capacity"], info[self.bob.id]["capacity"]), (32, 40)
        )
        weekend = (self.at("2030-01-12 00:00"), self.at("2030-01-14 00:00"), False)
        off = (self.at("2030-01-08 00:00"), self.at("2030-01-09 00:00"), "Time Off")
        self.assertEqual(info[self.bob.id]["unavailable"], [weekend])
        self.assertEqual(info[self.ann.id]["unavailable"], [weekend, off])

    def test_time_off_in_the_hours_of_a_day_is_the_whole_day(self):
        """Odoo keeps a day off as 8:00 to 17:00, and one of two hours as those."""
        self.leave(self.ann, "2030-01-08 08:00", "2030-01-08 17:00")
        self.leave(self.ann, "2030-01-09 13:00", "2030-01-09 17:00")
        self.leave(self.ann, "2030-01-10 10:00", "2030-01-10 12:00")
        closed = self.load()["info"][self.ann.id]["unavailable"]
        self.assertEqual(
            [each for each in closed if each[2]],
            [
                (self.at("2030-01-08 00:00"), self.at("2030-01-09 00:00"), "Time Off"),
                (self.at("2030-01-09 12:00"), self.at("2030-01-10 00:00"), "Time Off"),
            ],
        )

    def test_a_free_afternoon(self):
        self.calendar.attendance_ids.filtered(
            lambda line: line.dayofweek == "2" and line.day_period != "morning"
        ).unlink()
        closed = self.load()["info"][self.ann.id]["unavailable"]
        self.assertEqual(
            closed[0], (self.at("2030-01-09 12:00"), self.at("2030-01-10 00:00"), False)
        )

    def test_somebody_whose_contract_has_not_started(self):
        self.ann.employee_id.sudo().version_id.write(
            {"date_version": "2030-06-01", "contract_date_start": "2030-06-01"}
        )
        shift = self.shift(self.ann, "2030-01-07 08:00", "17:00")
        self.assertEqual(self.load()["info"][self.ann.id]["capacity"], 0)
        self.assertTrue(shift.is_outside_hours)

    def test_an_employee_sees_no_rows_of_others(self):
        self.published(self.bob, "2030-01-07 08:00", "17:00")
        self.assertIsNone(self.names(user=self.ann.user_id))
        self.assertFalse(self.load(user=self.ann.user_id)["records"])
        self.company.pan_planning_open_all = True
        self.leave(self.bob, "2030-01-08 00:00", "2030-01-09 00:00")
        result = self.load(user=self.ann.user_id)
        self.assertEqual(
            [row["name"] for row in result["rows"]], ["Open Shifts", "Ann", "Bob"]
        )
        self.assertEqual(
            set(result["info"][self.bob.id]), {"image"}, "not when Bob is off"
        )

    def test_hours_report(self):
        for day in range(7, 12):
            self.shift(self.ann, f"2030-01-{day:02} 08:00", "17:00")
        # Sunday evening here is Sunday in the week, whatever UTC says.
        self.published(self.ann, "2030-01-13 23:30", "2030-01-14 01:30")
        self.env.flush_all()
        row = (
            self.env["pan.planning.hours.report"]
            .with_user(self.planner)
            .search([("resource_id", "=", self.ann.id)])
        )
        self.assertEqual(str(row.week), "2030-01-07")
        self.assertEqual(
            (
                row.planned_hours,
                row.published_hours,
                row.contract_hours,
                row.difference,
            ),
            (42, 2, 40, 2),
        )

    def test_who_still_counts_on_a_deleted_shift(self):
        """It is gone from the timeline; the row says that the person was not told."""
        self.published(self.ann, "2030-01-08 08:00", "17:00").unlink()
        self.published(self.ann, "2030-01-15 08:00", "17:00").unlink()
        self.shift(self.bob, "2030-01-08 08:00", "17:00").unlink()
        info = self.load()["info"]
        self.assertEqual(info[self.ann.id]["note"], "1 cancelled, not sent")
        self.assertNotIn("note", info[self.bob.id])
        self.company.pan_planning_open_all = True
        self.assertNotIn("note", self.load(self.bob)["info"][self.ann.id])
        wizard = self.env["pan.planning.publish"].with_user(self.planner)
        wizard.create(
            {"first_day": "2030-01-07", "last_day": "2030-01-13"}
        ).action_publish()
        self.assertNotIn("note", self.load()["info"][self.ann.id])
