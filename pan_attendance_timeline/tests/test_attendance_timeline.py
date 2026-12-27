# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from freezegun import freeze_time

from odoo.exceptions import AccessError, UserError
from odoo.fields import Command, Datetime
from odoo.tests import Form, TransactionCase, new_test_user, tagged

DATES = ("check_in", "pan_stop")
NOW = "2030-01-09 13:00:00"
ALL = "base.group_user,hr_attendance.group_hr_attendance_user"
OFFICER = "base.group_user,hr_attendance.group_hr_attendance_officer"
# Monday 7 to Sunday 13 January in Amsterdam.
WEEK = {
    "start": "2030-01-06 23:00:00",
    "stop": "2030-01-13 23:00:00",
    "first_day": "2030-01-07",
    "last_day": "2030-01-13",
    "scale": "week",
}


@tagged("post_install", "-at_install")
class TestAttendanceTimeline(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        clock = freeze_time(NOW)
        clock.start()
        cls.addClassCleanup(clock.stop)
        cls.company = cls.env["res.company"].create({"name": "Workshop"})
        cls.env.user.write({"company_ids": [Command.link(cls.company.id)]})
        cls.env = cls.env(
            context={
                **cls.env.context,
                "allowed_company_ids": cls.company.ids,
                "tracking_disable": True,
            }
        )
        cls.manager, cls.officer, cls.user = (
            new_test_user(
                cls.env,
                f"attendance_{name}",
                groups=groups,
                company_id=cls.company.id,
                company_ids=[Command.set(cls.company.ids)],
                tz="Europe/Amsterdam",
            )
            for name, groups in (
                ("manager", ALL),
                ("officer", OFFICER),
                ("user", "base.group_user"),
            )
        )
        cls.saws, cls.paint = cls.env["hr.department"].create(
            [{"name": name, "company_id": cls.company.id} for name in ("Saws", "Paint")]
        )
        cls.ann, cls.bob, cls.cas = cls.env["hr.employee"].create(
            [
                {
                    "name": name,
                    "company_id": cls.company.id,
                    "department_id": department.id,
                    "attendance_manager_id": manager.id,
                    "user_id": user.id,
                    "tz": "Europe/Amsterdam",
                }
                for name, department, manager, user in (
                    ("Ann", cls.saws, cls.officer, cls.user),
                    ("Bob", cls.saws, cls.env["res.users"], cls.env["res.users"]),
                    ("Cas", cls.paint, cls.env["res.users"], cls.env["res.users"]),
                )
            ]
        )
        cls.company.resource_calendar_id.tz = "Europe/Amsterdam"
        cls.Attendance = cls.env["hr.attendance"]
        cls.done = cls.attend(cls.ann, "2030-01-08 08:00:00", "2030-01-08 16:00:00")
        cls.open = cls.attend(cls.ann, "2030-01-09 08:00:00")

    @classmethod
    def attend(cls, employee, start, stop=False):
        return cls.Attendance.create(
            {"employee_id": employee.id, "check_in": start, "check_out": stop}
        )

    def load(self, user=None, domain=(), names=(), group="employee_id"):
        return (
            self.Attendance.with_user(user or self.manager)
            .with_context(allowed_company_ids=self.company.ids)
            .pan_gantt_load(domain, [*DATES, *names], *DATES, [group], WEEK)
        )

    def drag(self, attendance, vals, user=None, seen=None):
        if seen is None:
            seen = {name: Datetime.to_string(attendance[name]) for name in DATES}
        attendance.with_user(user or self.manager).pan_gantt_write(vals, seen)

    # ------------------------------------------------------------------------------------------------- reading

    def test_who_is_there_runs_on_to_now(self):
        records = {each["id"]: each for each in self.load()["records"]}
        self.assertEqual(Datetime.to_string(records[self.open.id]["pan_stop"]), NOW)
        self.assertEqual(
            Datetime.to_string(records[self.done.id]["pan_stop"]),
            "2030-01-08 16:00:00",
        )

    def test_the_end_can_be_searched(self):
        both = self.done | self.open
        for operator, value, found in (
            (">", "2030-01-09 12:59:00", self.open),
            (">", NOW, self.Attendance),
            (">=", NOW, self.open),
            ("<", NOW, self.done),
            ("<=", NOW, both),
            (">", "2030-01-08 15:00:00", both),
        ):
            domain = [("id", "in", both.ids), ("pan_stop", operator, value)]
            self.assertEqual(self.Attendance.search(domain), found, (operator, value))
            self.assertEqual(both.filtered_domain(domain), found, (operator, value))
        ordered = self.Attendance.search(
            [("id", "in", both.ids)], order="pan_stop desc"
        )
        self.assertEqual(ordered.ids, [self.open.id, self.done.id])

    def test_errors_are_red(self):
        long = self.attend(self.bob, "2030-01-07 05:00:00", "2030-01-07 23:00:00")
        forgotten = self.attend(self.cas, "2030-01-08 07:00:00")
        colors = {
            each["id"]: each["color"] for each in self.load(names=["color"])["records"]
        }
        self.assertEqual(
            colors, {self.done.id: 0, self.open.id: 10, long.id: 1, forgotten.id: 1}
        )
        arch = self.env.ref("pan_attendance_timeline.hr_attendance_gantt").arch
        self.assertIn('danger="color == 1"', arch)

    def test_everybody_has_a_row(self):
        def names(user=None, domain=()):
            rows = self.load(user, domain)["rows"]
            return rows and [row["name"] for row in rows]

        self.assertEqual(names(), ["Ann", "Bob", "Cas"])
        self.assertEqual(names(domain=[("employee_id", "ilike", "bo")]), ["Bob"])
        self.assertEqual(names(domain=[("employee_id", "=", self.cas.id)]), ["Cas"])
        saws = [("employee_id.department_id", "=", self.saws.id)]
        self.assertEqual(names(domain=saws), ["Ann", "Bob"])
        self.assertEqual(
            names(domain=[("department_id", "child_of", self.saws.id)]), ["Ann", "Bob"]
        )
        self.assertEqual(
            names(domain=[("check_in", ">=", "2030-01-01 00:00:00")]),
            ["Ann", "Bob", "Cas"],
        )
        # A search for attendances shows who has one.
        self.assertIsNone(names(domain=[("check_out", "=", False)]))
        # An officer the people they approve; somebody else only their own.
        self.assertEqual(names(self.officer), ["Ann"])
        self.assertIsNone(names(self.user))
        self.assertEqual(len(self.load(self.user)["records"]), 2)

    def test_hours_and_time_off_of_a_row(self):
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Dentist",
                "resource_id": self.bob.resource_id.id,
                "calendar_id": self.bob.resource_calendar_id.id,
                "company_id": self.company.id,
                "date_from": "2030-01-08 07:00:00",
                "date_to": "2030-01-08 16:00:00",
            }
        )
        info = self.load()["info"]
        self.assertEqual(info[self.ann.id]["capacity"], 40)
        self.assertEqual(info[self.bob.id]["capacity"], 32)
        self.assertGreater(
            len(info[self.bob.id]["unavailable"]),
            0,
        )

    # ------------------------------------------------------------------------------------------------ changing

    def test_a_drag_writes_the_check_out(self):
        self.drag(
            self.done,
            {"check_in": "2030-01-07 08:00:00", "pan_stop": "2030-01-07 17:00:00"},
        )
        self.assertEqual(
            self.done.check_out, Datetime.to_datetime("2030-01-07 17:00:00")
        )
        self.assertEqual(self.done.worked_hours, 8)

    def test_who_is_there_stays_there(self):
        self.drag(
            self.open,
            {"check_in": "2030-01-09 07:00:00", "pan_stop": "2030-01-09 12:00:00"},
        )
        self.assertEqual(
            self.open.check_in, Datetime.to_datetime("2030-01-09 07:00:00")
        )
        self.assertFalse(self.open.check_out)
        with self.assertRaises(UserError):
            self.drag(self.open, {"pan_stop": "2030-01-09 12:00:00"})
        with self.assertRaises(UserError):
            self.drag(
                self.open,
                {"check_in": "2030-01-09 14:00:00", "pan_stop": "2030-01-09 19:00:00"},
            )

    def test_an_old_screen(self):
        seen = {"check_in": "2030-01-09 08:00:00", "pan_stop": NOW}
        # A minute later it is still the same attendance.
        with freeze_time("2030-01-09 13:01:00"):
            self.drag(self.open, {"check_in": "2030-01-09 07:30:00"}, seen=seen)
        seen["check_in"] = "2030-01-09 07:30:00"
        self.open.check_out = "2030-01-09 13:02:00"
        with self.assertRaises(UserError):
            self.drag(self.open, {"check_in": "2030-01-09 07:00:00"}, seen=seen)

    def test_rights_are_those_of_odoo(self):
        vals = {"check_in": "2030-01-08 07:00:00", "pan_stop": "2030-01-08 15:00:00"}
        self.drag(self.done, vals, self.officer)
        bobs = self.attend(self.bob, "2030-01-08 08:00:00", "2030-01-08 16:00:00")
        for attendance, user in ((bobs, self.officer), (self.done, self.user)):
            with self.assertRaises(AccessError):
                self.drag(attendance, {"check_in": "2030-01-08 06:00:00"}, user)

    def test_a_new_one_from_the_timeline(self):
        attendance = self.Attendance.with_context(
            default_employee_id=self.bob.id,
            default_check_in="2030-01-07 08:00:00",
            default_pan_stop="2030-01-07 12:00:00",
        )
        with Form(attendance) as form:
            self.assertEqual(
                form.check_out, Datetime.to_datetime("2030-01-07 12:00:00")
            )

    # ---------------------------------------------------------------------------------------------- the action

    def test_in_the_view_switcher(self):
        action = self.env.ref("hr_attendance.hr_attendance_action")
        self.assertEqual(
            [mode for __, mode in action.views], ["list", "pan_gantt", "form"]
        )
        self.assertNotIn("pan_gantt", action.view_mode)

    def test_two_of_one_day_move_together(self):
        both = self.attend(self.bob, "2030-01-08 07:00:00", "2030-01-08 11:00:00")
        both |= self.attend(self.bob, "2030-01-08 11:30:00", "2030-01-08 16:00:00")
        for hours in ("08 12 12 17", "07 11 11 16"):
            first, noon, again, end = hours.split()
            times = [(f"{first}:00", f"{noon}:00"), (f"{again}:30", f"{end}:00")]
            self.Attendance.pan_gantt_write_many(
                [
                    [
                        one.id,
                        {
                            "check_in": f"2030-01-08 {start}:00",
                            "pan_stop": f"2030-01-08 {stop}:00",
                        },
                        {},
                    ]
                    for one, (start, stop) in zip(both, times, strict=True)
                ]
            )
            self.assertEqual(
                [(f"{one.check_in:%H:%M}", f"{one.check_out:%H:%M}") for one in both],
                times,
            )
