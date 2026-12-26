# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import fields
from odoo.addons.pan_planning.tests.common import PlanningCase
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import Form, HttpCase, tagged


@tagged("post_install", "-at_install")
class TestProject(PlanningCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.planner.group_ids |= cls.env.ref("project.group_project_user")
        cls.project, cls.other = cls.env["project.project"].create(
            [
                {"name": name, "company_id": cls.company.id, "allow_timesheets": True}
                for name in ("Extension", "Garden")
            ]
        )
        cls.task, cls.other_task = cls.env["project.task"].create(
            [
                {"name": "Roof", "project_id": cls.project.id},
                {"name": "Hedge", "project_id": cls.other.id},
            ]
        )

    def test_a_task_brings_its_project_and_goes_with_it(self):
        shift = self.shift(self.ann, "2030-01-07 08:00", "17:00", task_id=self.task.id)
        self.assertEqual(shift.project_id, self.project)
        shift.project_id = self.other
        self.assertFalse(shift.task_id)
        shift.task_id = self.task
        self.assertEqual((shift.project_id, shift.task_id), (self.project, self.task))
        with Form(shift) as form:
            form.project_id = self.other
            self.assertFalse(form.task_id)
            form.task_id = self.other_task
        self.assertEqual(shift.project_id, self.other)

    def test_a_task_that_goes_to_another_project(self):
        shift = self.shift(self.ann, "2030-01-07 08:00", "17:00", task_id=self.task.id)
        self.task.project_id = self.other
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual((shift.project_id, shift.task_id), (self.other, self.task))
        self.assertEqual(
            (self.project.pan_planned_hours, self.other.pan_planned_hours), (0, 8)
        )

    def test_an_employee_does_not_read_the_hours_of_drafts(self):
        self.ann.user_id.group_ids |= self.env.ref(
            "project.group_project_user"
        ) | self.env.ref("hr_timesheet.group_hr_timesheet_user")
        self.shift(self.ann, "2030-01-07 08:00", "17:00", task_id=self.task.id)
        for record in (self.task, self.project):
            self.assertEqual(
                record.with_user(self.planner).read(["pan_planned_hours"])[0][
                    "pan_planned_hours"
                ],
                8,
            )
            with self.assertRaises(AccessError):
                record.with_user(self.ann.user_id).read(["pan_planned_hours"])
        # The list of tasks opens without it.
        view = self.env["project.task"].with_user(self.ann.user_id)
        self.assertNotIn("pan_planned_hours", view.get_view(view_type="list")["arch"])

    def test_a_copy_and_a_repeat_take_them_along(self):
        shift = self.shift(
            self.ann,
            "2030-01-07 08:00",
            "17:00",
            task_id=self.task.id,
            is_repeated=True,
            repeat_type="number",
            repeat_number=2,
        )
        repeated = self.Shift.search([("repeat_id", "=", shift.repeat_id.id)])
        copies = self.Shift._copy_week(
            self.at("2030-01-14 12:00").date(), [("id", "=", shift.copy().id)]
        )
        for each in (*repeated, *copies):
            self.assertEqual((each.project_id, each.task_id), (self.project, self.task))

    def test_the_employee_sees_the_task_as_it_was_sent(self):
        shift = self.published(
            self.ann, "2030-01-07 08:00", "17:00", task_id=self.task.id
        )
        shift.task_id = self.other_task
        self.assertTrue(shift.to_resend)
        seen = self.seen(self.ann, shift)
        self.assertEqual((seen.project_id, seen.task_id), (self.project, self.task))
        # Also for who has no right to projects at all.
        spec = {"task_id": {"fields": {"display_name": {}}}}
        self.assertEqual(seen.web_read(spec)[0]["task_id"]["display_name"], "Roof")
        with self.mails() as mails:
            shift._publish()
        text = " ".join(mails[0].body_html.split())
        self.assertIn("Was: Bar, Extension, Roof", text)
        self.assertIn("Bar, Garden, Hedge", text)
        shift.unlink()
        gone = self.seen(self.ann).search([])
        self.assertEqual(gone.task_id, self.other_task)

    def test_planned_next_to_worked(self):
        self.shift(self.ann, "2030-01-07 08:00", "17:00", task_id=self.task.id)
        # Monday morning in Amsterdam is Sunday in UTC.
        self.shift(self.bob, "2030-01-14 00:30", "06:30", project_id=self.project.id)
        self.env["account.analytic.line"].create(
            {
                "name": "Work",
                "employee_id": self.ann.employee_id.id,
                "project_id": self.project.id,
                "task_id": self.task.id,
                "date": "2030-01-08",
                "unit_amount": 5,
            }
        )
        self.assertEqual(
            (self.task.pan_planned_hours, self.task.effective_hours), (8, 5)
        )
        self.assertEqual(self.project.pan_planned_hours, 14)
        self.planner.group_ids |= self.env.ref(
            "hr_timesheet.group_hr_timesheet_approver"
        )
        report = self.env["pan.planning.worked.report"].with_user(self.planner)
        here = [("project_id", "=", self.project.id)]
        self.assertEqual(
            report._read_group(
                here,
                ["task_id"],
                ["planned_hours:sum", "worked_hours:sum", "difference:sum"],
            ),
            [
                (self.task.with_user(self.planner), 8, 5, -3),
                (self.env["project.task"], 6, 0, -6),
            ],
        )
        self.assertEqual(
            {str(day) for day in report.search(here).mapped("day")},
            {"2030-01-07", "2030-01-08", "2030-01-14"},
        )

    def test_the_buttons_open_the_shifts(self):
        shift = self.shift(self.ann, "2030-01-07 08:00", "17:00", task_id=self.task.id)
        self.shift(self.ann, "2030-01-08 08:00", "17:00")
        for record in (self.task, self.project):
            action = record.with_user(self.planner).action_pan_shifts()
            self.assertEqual(self.Shift.search(action["domain"]), shift)

    def test_a_project_of_another_company(self):
        other = self.env["res.company"].create({"name": "Other"})
        self.other.company_id = other
        with self.assertRaises(ValidationError):
            self.shift(self.ann, "2030-01-07 08:00", "17:00", project_id=self.other.id)


@tagged("post_install", "-at_install")
class TestProjectLink(HttpCase):
    def test_the_link_shows_the_task(self):
        company = self.env.company
        company.pan_planning_links = True
        employee = self.env["hr.employee"].create(
            {"name": "Linda Link", "company_id": company.id}
        )
        project = self.env["project.project"].create({"name": "Extension"})
        task = self.env["project.task"].create(
            {"name": "Roof", "project_id": project.id}
        )
        start = fields.Datetime.now() + timedelta(days=2)
        self.env["pan.planning.shift"].create(
            {
                "resource_id": employee.resource_id.id,
                "start": start,
                "stop": start + timedelta(hours=4),
                "task_id": task.id,
            }
        )._publish()
        link = self.env["pan.planning.link"].create(
            {"resource_id": employee.resource_id.id}
        )
        self.assertIn("Extension, Roof", self.url_open(f"/planning/{link.token}").text)
