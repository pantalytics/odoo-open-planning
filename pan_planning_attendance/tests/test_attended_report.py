# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_planning.tests.common import PlanningCase
from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import tagged

REPORT = "pan.planning.attended.report"


@tagged("post_install", "-at_install")
class TestAttendedReport(PlanningCase):
    def attend(self, resource, start, stop=None, **values):
        """An attendance by the clock on the wall."""
        if stop and "-" not in stop:
            stop = f"{start[:10]} {stop}"
        return self.env["hr.attendance"].create(
            {
                "employee_id": resource.employee_id.id,
                "check_in": self.at(start),
                "check_out": stop and self.at(stop),
                **values,
            }
        )

    def rows(self, resource, user=None):
        """What the report says of somebody: day, planned, attended, difference, status."""
        records = (
            self.env[REPORT]
            .with_user(user or self.planner)
            .search([("employee_id", "=", resource.employee_id.id)], order="day")
        )
        return [
            (
                str(each.day),
                each.planned_hours,
                each.attended_hours,
                each.difference,
                each.status,
            )
            for each in records
        ]

    def test_a_night_cut_in_two(self):
        """One attendance over both halves: its hours stay with one of them, and nobody was absent."""
        self.shift(self.ann, "2030-01-07 22:00", "2030-01-08 02:00")
        self.shift(self.ann, "2030-01-08 02:00", "2030-01-08 06:00")
        self.shift(self.ann, "2030-01-01 08:00", "17:00")
        self.attend(self.ann, "2030-01-07 22:00", "2030-01-08 06:00")
        rows = self.rows(self.ann)
        self.assertEqual(
            [(row[0], row[4]) for row in rows],
            [("2030-01-01", "absent"), ("2030-01-07", "both"), ("2030-01-08", "both")],
        )
        self.assertEqual([row[2] for row in rows[1:]], [8, 0])

    def test_planned_next_to_attended(self):
        self.shift(self.ann, "2030-01-07 08:00", "17:00")
        self.attend(self.ann, "2030-01-07 08:00", "12:00")
        self.attend(self.ann, "2030-01-07 13:00", "18:00")
        self.shift(self.ann, "2030-01-01 08:00", "17:00")
        self.attend(self.ann, "2030-01-05 09:00", "12:00")
        self.assertEqual(
            self.rows(self.ann),
            [
                ("2030-01-01", 8, 0, -8, "absent"),
                ("2030-01-05", 0, 3, 3, "extra"),
                ("2030-01-07", 8, 9, 1, "both"),
            ],
        )
        weeks = self.env[REPORT]._read_group(
            [("employee_id", "=", self.ann.employee_id.id)],
            ["week:week"],
            ["planned_hours:sum", "attended_hours:sum", "difference:sum"],
        )
        self.assertEqual([each[1:] for each in weeks], [(8, 3, -5), (8, 9, 1)])

    def test_what_is_still_to_come(self):
        self.shift(self.ann, "2030-01-07 08:00", "17:00")
        self.assertEqual(self.rows(self.ann)[0][-1], "coming")

    def test_who_is_there_now_is_there(self):
        # It is 10:00 on Wednesday the 2nd.
        self.shift(self.ann, "2030-01-02 08:00", "17:00")
        self.attend(self.ann, "2030-01-02 07:58")
        self.assertEqual(self.rows(self.ann), [("2030-01-02", 8, 0, -8, "both")])

    def test_a_night_counts_once_and_on_the_day_it_was_planned(self):
        self.shift(self.ann, "2030-01-07 23:55", "2030-01-08 07:55")
        self.attend(self.ann, "2030-01-08 00:05", "03:00")
        self.attend(self.ann, "2030-01-08 03:30", "08:00")
        self.shift(self.ann, "2030-01-10 00:05", "06:05")
        self.attend(self.ann, "2030-01-09 23:50", "2030-01-10 06:00")
        rows = self.rows(self.ann)
        self.assertEqual(
            [(each[0], each[-1]) for each in rows],
            [("2030-01-07", "both"), ("2030-01-10", "both")],
        )
        attended = self.env["hr.attendance"].search(
            [("employee_id", "=", self.ann.employee_id.id)]
        )
        self.assertAlmostEqual(
            sum(each[2] for each in rows), sum(attended.mapped("worked_hours")), 2
        )

    def test_who_forgets_to_check_out(self):
        # In at 9 on Monday, an hour late, and never out: Tuesday has more hours in common.
        self.shift(self.ann, "2029-12-31 08:00", "17:00")
        self.shift(self.ann, "2030-01-01 08:00", "17:00")
        self.attend(self.ann, "2029-12-31 09:00")
        self.assertEqual(
            [(each[0], each[-1]) for each in self.rows(self.ann)],
            [("2029-12-31", "both"), ("2030-01-01", "absent")],
        )

    def test_a_shift_of_a_week(self):
        self.shift(self.ann, "2030-01-07 08:00", "2030-01-13 17:00")
        for day in ("07", "08", "10", "13"):
            self.attend(self.ann, f"2030-01-{day} 08:00", "12:00")
        rows = self.rows(self.ann)
        self.assertEqual([(each[0], each[2]) for each in rows], [("2030-01-07", 16)])

    def test_two_shifts_and_one_attendance(self):
        self.shift(self.ann, "2030-01-07 08:00", "12:00")
        self.shift(self.ann, "2030-01-07 13:00", "17:00")
        self.attend(self.ann, "2030-01-07 08:00", "17:00")
        self.assertEqual(self.rows(self.ann), [("2030-01-07", 8, 8, 0, "both")])

    def test_the_change_of_the_clock(self):
        """The night of 30 to 31 March 2030 has an hour less, the one of 26 to 27 October an hour more."""
        for start, stop in (
            ("2030-03-30 23:00", "2030-03-31 07:00"),
            ("2030-10-26 23:00", "2030-10-27 07:00"),
        ):
            self.shift(self.ann, start, stop)
            self.attend(self.ann, start, stop)
        rows = self.rows(self.ann)
        self.assertEqual([each[0] for each in rows], ["2030-03-30", "2030-10-26"])
        self.assertEqual({each[-1] for each in rows}, {"both"})
        for row, attendance in zip(
            rows,
            self.env["hr.attendance"].search(
                [("employee_id", "=", self.ann.employee_id.id)], order="check_in"
            ),
            strict=True,
        ):
            self.assertAlmostEqual(row[2], attendance.worked_hours, 2)

    def test_the_day_is_by_the_clock_of_the_person(self):
        self.bob.tz = "Asia/Tokyo"
        # 23:30 on Sunday in Amsterdam is Monday morning in Tokyo.
        self.attend(self.bob, "2030-01-06 23:30", "2030-01-07 03:30")
        self.assertEqual(self.rows(self.bob)[0][0], "2030-01-07")

    def test_an_absence_that_odoo_wrote_down_is_nobody_there(self):
        self.shift(self.ann, "2030-01-01 08:00", "17:00")
        self.attend(
            self.ann,
            "2030-01-01 12:00:00",
            "12:00:01",
            in_mode="technical",
            out_mode="technical",
        )
        self.assertEqual(self.rows(self.ann), [("2030-01-01", 8, 0, -8, "absent")])

    def test_who_sees_it(self):
        self.attend(self.ann, "2030-01-07 08:00", "12:00")
        self.attend(self.bob, "2030-01-07 08:00", "12:00")
        everybody = self.make_user(
            "all", "base.group_user,hr_attendance.group_hr_attendance_user"
        )
        officer = self.make_user(
            "officer", "base.group_user,hr_attendance.group_hr_attendance_officer"
        )
        self.ann.employee_id.attendance_manager_id = officer
        for user, ann, bob in (
            (self.planner, 1, 1),
            (everybody, 1, 1),
            (officer, 1, 0),
        ):
            seen = len(self.rows(self.ann, user)), len(self.rows(self.bob, user))
            self.assertEqual(seen, (ann, bob), user.name)
        with self.assertRaises(AccessError):
            self.rows(self.ann, self.ann.user_id)

    def test_another_company(self):
        self.attend(self.ann, "2030-01-07 08:00", "12:00")
        other = self.env["res.company"].create({"name": "Elsewhere"})
        self.planner.write(
            {"company_ids": [Command.set(other.ids)], "company_id": other.id}
        )
        report = self.env[REPORT].with_user(self.planner)
        self.assertFalse(report.with_context(allowed_company_ids=other.ids).search([]))
