# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime, timedelta

from lxml import etree

from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger
from odoo.tools.safe_eval import safe_eval

DATES = ("start_datetime", "stop_datetime")
OFFICER = "hr_holidays.group_hr_holidays_user"
# January in Amsterdam.
MONTH = {
    "start": "2029-12-31 23:00:00",
    "stop": "2030-01-31 23:00:00",
    "first_day": "2030-01-01",
    "last_day": "2030-01-31",
    "scale": "month",
}


@tagged("post_install", "-at_install")
class TestHolidaysTimeline(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create({"name": "Workshop"})
        cls.env.user.write(
            {
                "company_ids": [Command.link(cls.company.id)],
                "company_id": cls.company.id,
            }
        )
        cls.env = cls.env(
            context=dict(cls.env.context, allowed_company_ids=cls.company.ids)
        )
        cls.officer, cls.colleague = (
            cls.user_of(name, groups)
            for name, groups in (("officer", OFFICER), ("colleague", "base.group_user"))
        )
        department = cls.env["hr.department"].create(
            {"name": "Saws", "company_id": cls.company.id}
        )
        cls.ann, cls.bob = cls.env["hr.employee"].create(
            [
                {
                    "name": name,
                    "company_id": cls.company.id,
                    "department_id": department.id,
                    "tz": "Europe/Amsterdam",
                }
                for name in ("Ann", "Bob")
            ]
        )
        (cls.ann | cls.bob).resource_calendar_id.tz = "Europe/Amsterdam"
        cls.type = cls.env["hr.leave.type"].create(
            {
                "name": "Surgery",
                "requires_allocation": False,
                "leave_validation_type": "hr",
                "company_id": cls.company.id,
            }
        )
        cls.approved, cls.asked = (
            cls.env["hr.leave"].create(
                {
                    "employee_id": employee.id,
                    "holiday_status_id": cls.type.id,
                    "name": "Knee",
                    "request_date_from": day,
                    "request_date_to": day,
                }
            )
            for employee, day in ((cls.ann, "2030-01-08"), (cls.bob, "2030-01-09"))
        )
        cls.approved.action_approve()
        cls.env.flush_all()

    @classmethod
    def user_of(cls, name, groups, company=None):
        company = company or cls.company
        return new_test_user(
            cls.env,
            f"timeline_leave_{name}",
            groups=groups,
            tz="Europe/Amsterdam",
            company_id=company.id,
            company_ids=[Command.set(company.ids)],
        )

    def load(self, user, fields=(), group_by=("department_id", "employee_id")):
        self.env.invalidate_all()
        return (
            self.env["hr.leave.report.calendar"]
            .with_user(user)
            .with_context(allowed_company_ids=user.company_ids.ids)
            .pan_gantt_load(
                [("employee_id", "in", (self.ann | self.bob).ids)],
                [
                    "employee_id",
                    "pan_reason",
                    "is_hatched",
                    "duration_display",
                    *fields,
                ],
                *DATES,
                list(group_by),
                MONTH,
            )
        )

    def test_a_colleague_sees_who_and_not_why(self):
        records = self.load(self.colleague)["records"]
        self.assertEqual(
            [
                (record["employee_id"][1], record["pan_reason"], record["is_hatched"])
                for record in records
            ],
            [("Ann", "Time Off", False), ("Bob", "Time Off", True)],
        )
        self.assertNotIn("Surgery", str(records))
        self.assertNotIn("Knee", str(records))
        with (
            mute_logger("odoo.addons.base.models.ir_model", "odoo.models"),
            self.assertRaises(AccessError),
        ):
            self.load(self.colleague, ["holiday_status_id"])

    def test_an_officer_sees_the_type(self):
        records = self.load(self.officer)["records"]
        self.assertEqual(
            [record["pan_reason"] for record in records], ["Surgery", "Surgery"]
        )

    def test_a_refused_one_is_red(self):
        """With the filters away the refused ones are there too, and those people are at work."""
        self.approved.action_refuse()
        Calendar = self.env["hr.leave.report.calendar"]
        view = self.env.ref("pan_holidays_timeline.hr_leave_report_calendar_gantt")
        arch = etree.fromstring(Calendar.get_view(view.id, "pan_gantt")["arch"])
        records = self.load(self.colleague, ["state"])["records"]
        self.assertEqual(
            {
                record["employee_id"][1]: safe_eval(arch.get("danger"), record)
                for record in records
            },
            {"Ann": True, "Bob": False},
        )

    def test_leave_over_the_change_of_the_clock(self):
        """Friday to Monday is from 8:00 to 17:00 by the clock on both sides, on the bar and on the grey days."""
        for friday, monday, start, stop, grey in (
            (
                "2030-03-29",
                "2030-04-01",
                "2030-03-29 07:00:00",
                "2030-04-01 15:00:00",
                ("2030-03-28 23:00:00", "2030-04-01 22:00:00"),
            ),
            (
                "2030-10-25",
                "2030-10-28",
                "2030-10-25 06:00:00",
                "2030-10-28 16:00:00",
                ("2030-10-24 22:00:00", "2030-10-28 23:00:00"),
            ),
        ):
            leave = self.env["hr.leave"].create(
                {
                    "employee_id": self.ann.id,
                    "holiday_status_id": self.type.id,
                    "request_date_from": friday,
                    "request_date_to": monday,
                }
            )
            leave.action_approve()
            self.env.flush_all()
            self.env.invalidate_all()
            seen = self.env["hr.leave.report.calendar"].browse(leave.id)
            self.assertEqual(
                (str(seen.start_datetime), str(seen.stop_datetime)), (start, stop)
            )
            # By the clock of who looks.
            resource = self.ann.resource_id.with_user(self.colleague).sudo()
            period = [datetime.fromisoformat(moment) for moment in grey]
            period[0] -= timedelta(days=3)
            period[1] += timedelta(days=3)
            info = resource._pan_get_row_info(*period)[resource.id]
            away = [closed[:2] for closed in info["unavailable"] if closed[2]]
            self.assertEqual([tuple(map(str, days)) for days in away], [grey])

    def test_nobody_from_another_company(self):
        company = self.env["res.company"].create({"name": "Other"})
        other = self.user_of("other", OFFICER, company)
        self.assertEqual(self.load(other)["records"], [])

    @mute_logger("odoo.addons.base.models.ir_model")
    def test_a_portal_user_gets_nothing(self):
        portal = self.user_of("portal", "base.group_portal")
        with self.assertRaises(AccessError):
            self.load(portal)

    def test_closed_days_are_grey_and_the_own_leave_is_a_bar(self):
        self.env["resource.calendar.leaves"].create(
            {
                "name": "New year",
                "company_id": self.company.id,
                "calendar_id": False,
                "date_from": "2030-01-01 07:00:00",
                "date_to": "2030-01-01 16:00:00",
            }
        )
        info = self.load(self.colleague)["info"][self.ann.id]
        named = [closed for closed in info["unavailable"] if closed[2]]
        self.assertEqual(
            named,
            [(datetime(2029, 12, 31, 23), datetime(2030, 1, 1, 23), "New year")],
        )
        saturday = datetime(2030, 1, 4, 23)
        self.assertIn((saturday, datetime(2030, 1, 6, 23), False), info["unavailable"])

    def test_the_timeline_is_beside_the_calendar(self):
        action = self.env.ref("hr_holidays.action_hr_holidays_dashboard")
        self.assertEqual([mode for __, mode in action.views], ["calendar", "pan_gantt"])
        # Nothing on Odoo's own action that stays after this module is gone.
        self.assertNotIn("pan_gantt", action.view_mode)
