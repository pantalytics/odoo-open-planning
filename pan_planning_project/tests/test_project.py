# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import fields
from odoo.addons.pan_planning.tests.common import PlanningCase
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import Form, HttpCase, tagged
from odoo.tools.safe_eval import safe_eval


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

    def test_a_template_brings_its_project(self):
        template = self.env["pan.planning.template"].create(
            {"start_time": 8, "end_time": 12, "project_id": self.project.id}
        )
        self.assertEqual(template.name, "08:00 - 12:00 Extension")
        with Form(self.Shift.with_context(default_start="2030-01-07 08:00:00")) as form:
            form.resource_id = self.ann
            form.template_id = template
        shift = form.record
        self.assertEqual((shift.project_id, shift.role_id), (self.project, self.bar))
        days = self.Shift.action_create_days(
            {"template_id": template.id, "company_id": self.company.id}, ["2030-01-08"]
        )
        self.assertEqual(self.Shift.browse(days).project_id, self.project)
        # Saved as template it is another one than without the project.
        shift.project_id = self.other
        made = shift.sudo()._get_or_make_template()
        self.assertEqual(
            (made.name, made.role_id), ("08:00 - 12:00 Bar, Garden", self.bar)
        )
        self.assertEqual(shift.sudo()._get_or_make_template(), made)

    def test_another_template_leaves_no_project_behind(self):
        Template = self.env["pan.planning.template"]
        of_project, of_other, plain = Template.create(
            [
                {"start_time": 8, "end_time": 12, "project_id": self.project.id},
                {"start_time": 9, "end_time": 12, "project_id": self.other.id},
                {"start_time": 10, "end_time": 12},
            ]
        )
        new = self.Shift.with_context(default_start="2030-01-07 08:00:00")
        with Form(new) as form:
            form.resource_id = self.ann
            form.template_id = of_project
            form.template_id = of_other
            self.assertEqual(form.project_id, self.other)
            form.template_id = plain
            self.assertFalse(form.project_id)
            form.project_id = self.project
            form.template_id = of_other
            self.assertEqual(form.project_id, self.project, "the planner chose it")
        with Form(new.with_context(default_project_id=self.project.id)) as form:
            for template in (of_other, plain, of_project, plain):
                form.template_id = template
                self.assertEqual(form.project_id, self.project, "of the row")
            form.template_id = of_other
        # Also on a shift that was saved with its template.
        with Form(new) as form:
            form.resource_id = self.ann
            form.template_id = of_project
        with Form(form.record) as form:
            form.template_id = plain
        self.assertFalse(form.record.project_id)
        # Who chose a task chose its project.
        with Form(new) as form:
            form.resource_id = self.ann
            form.template_id = of_project
            form.task_id = self.task
            form.template_id = plain
            self.assertEqual(form.task_id, self.task)

    def test_templates_of_a_project_one_may_not_open(self):
        """Offered to who plans, as shifts show the project too; not one of another company."""
        self.project.privacy_visibility = "followers"
        other = self.env["res.company"].create({"name": "Other"})
        secret = self.env["project.project"].create(
            {"name": "Secret", "company_id": other.id}
        )
        ours, theirs = self.env["pan.planning.template"].create(
            [
                {"start_time": 8, "end_time": 12, "project_id": project.id}
                for project in (self.project, secret)
            ]
        )
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertFalse(self.project.with_user(self.planner).has_access("read"))
        Template = self.env["pan.planning.template"].with_user(self.planner)
        names = {"company_id": self.company.id, "template_role_ids": []}
        domain = safe_eval(self.Shift._fields["template_id"].domain, names)
        offered = dict(Template.name_search("", domain))
        self.assertEqual(offered.get(ours.id), "08:00 - 12:00 Extension")
        self.assertNotIn(theirs.id, Template.search([]).ids)
        with self.assertRaises(AccessError):
            theirs.with_user(self.planner).read(["name"])
        # On a shift that still has it the name says nothing of the project.
        self.assertEqual(
            theirs.with_user(self.planner).sudo().display_name, "08:00 - 12:00"
        )
        with Form(self.Shift.with_context(default_start="2030-01-07 08:00:00")) as form:
            form.resource_id = self.ann
            form.template_id = ours.with_user(self.planner)
        self.assertEqual(form.record.sudo().project_id, self.project)

    def test_templates_of_a_project_that_is_no_choice(self):
        """Of another company, or archived."""
        Template = self.env["pan.planning.template"]
        template = Template.create(
            {"start_time": 8, "end_time": 12, "project_id": self.project.id}
        )
        names = {"company_id": self.company.id, "template_role_ids": []}

        def offered():
            domain = safe_eval(self.Shift._fields["template_id"].domain, names)
            return template in Template.search(domain)

        self.assertTrue(offered())
        self.project.active = False
        self.assertFalse(offered())
        self.project.active = True
        names["company_id"] = self.env["res.company"].create({"name": "Other"}).id
        self.assertFalse(offered())

    def test_a_row_for_every_open_project(self):
        done = self.env["project.project.stage"].create({"name": "Done", "fold": True})
        self.env["project.project"].create(
            {"name": "Old", "company_id": self.company.id, "stage_id": done.id}
        )
        other = self.env["res.company"].create({"name": "Other"})
        self.env["project.project"].create({"name": "Theirs", "company_id": other.id})

        def rows(domain=()):
            found = self.Shift._pan_gantt_rows("project_id", list(domain), None, None)
            return [
                row["name"]
                for row in found
                if row["name"] in ("Extension", "Garden", "Old", "Theirs")
            ]

        self.assertEqual(sorted(rows()), ["Extension", "Garden"])
        self.assertEqual(rows([("project_id", "ilike", "gard")]), ["Garden"])
        self.assertEqual(
            sorted(rows([("state", "=", "draft")])), ["Extension", "Garden"]
        )

    def test_progress_of_what_has_started(self):
        """Today is Wednesday 2 January, 10:00 in Amsterdam."""
        self.planner.group_ids |= self.env.ref(
            "hr_timesheet.group_hr_timesheet_approver"
        )
        monday, today, later = (
            self.shift(
                self.ann, f"2030-01-{day} 08:00", "17:00", project_id=self.project.id
            )
            for day in ("01", "02", "03")
        )
        on_task = self.shift(
            self.ann, "2030-01-02 08:00", "12:00", task_id=self.task.id
        )
        bobs = self.shift(
            self.bob, "2030-01-02 08:00", "17:00", project_id=self.project.id
        )

        def work(day, amount, **values):
            self.env["account.analytic.line"].create(
                {
                    "name": "Work",
                    "employee_id": self.ann.employee_id.id,
                    "project_id": self.project.id,
                    "date": f"2030-01-{day}",
                    "unit_amount": amount,
                    **values,
                }
            )

        work("01", 12)
        work("02", 2)
        work("02", 3, task_id=self.task.id)
        work("02", 5, project_id=self.other.id)
        work("03", 1)
        shifts = monday | today | later | on_task | bobs
        self.assertEqual(shifts.mapped("pan_worked_hours"), [12, 2, 0, 3, 0])
        self.assertEqual(shifts.mapped("pan_progress"), [150, 25, 0, 75, 0])
        # One at a time it is the same.
        self.env.invalidate_all()
        self.assertEqual(today.pan_worked_hours, 2)

    def test_progress_only_for_who_reads_timesheets(self):
        shift = self.shift(
            self.ann, "2030-01-02 08:00", "17:00", project_id=self.project.id
        )
        self.env["account.analytic.line"].create(
            {
                "name": "Work",
                "employee_id": self.ann.employee_id.id,
                "project_id": self.project.id,
                "date": "2030-01-02",
                "unit_amount": 4,
            }
        )
        self.assertEqual(shift.read(["pan_progress"])[0]["pan_progress"], 0)
        with self.assertRaises(AccessError):
            shift.read(["pan_worked_hours"])
        self.assertNotIn(
            "pan_worked_hours", self.Shift.get_view(view_type="pan_gantt")["arch"]
        )

    def test_progress_takes_no_query_per_shift(self):
        self.planner.group_ids |= self.env.ref(
            "hr_timesheet.group_hr_timesheet_approver"
        )

        def queries(days):
            shifts = self.Shift.browse(
                self.shift(
                    person, f"2029-12-{day} 08:00", "17:00", project_id=self.project.id
                ).id
                for day in days
                for person in (self.ann, self.bob)
            )
            self.env.flush_all()
            self.env.invalidate_all()
            before = self.env.cr.sql_log_count
            shifts.mapped("pan_progress")
            return self.env.cr.sql_log_count - before

        queries([24])
        self.assertLessEqual(queries(range(10, 20)), queries([26]))

    def test_the_buttons_open_the_shifts(self):
        shift = self.shift(self.ann, "2030-01-07 08:00", "17:00", task_id=self.task.id)
        self.shift(self.ann, "2030-01-08 08:00", "17:00")
        for record in (self.task, self.project):
            action = record.with_user(self.planner).action_pan_shifts()
            self.assertEqual(self.Shift.search(action["domain"]), shift)
            new = self.Shift.with_context(
                default_start="2030-01-07 08:00:00",
                default_stop="2030-01-07 12:00:00",
                **action["context"],
            )
            new = Form(new).save()
            self.assertEqual(new.project_id, self.project)
            self.assertEqual(
                new.task_id.id, record.id if record == self.task else False
            )
            new.unlink()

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
