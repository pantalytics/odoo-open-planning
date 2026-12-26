# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import date, datetime, timedelta

from lxml import etree

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Command
from odoo.tests import Form, TransactionCase, freeze_time, tagged

DATES = ("pan_planned_start", "date_deadline")
# A week in Amsterdam, in winter.
WEEK = {
    "start": "2030-01-06 23:00:00",
    "stop": "2030-01-13 23:00:00",
    "first_day": "2030-01-07",
    "last_day": "2030-01-13",
    "scale": "week",
}


@tagged("post_install", "-at_install")
class TestProjectTimeline(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.tz = "Europe/Amsterdam"
        cls.ann, cls.bob = (
            mail_new_test_user(
                cls.env,
                f"timeline_{name}",
                groups="project.group_project_user",
                name=name,
                tz="Europe/Amsterdam",
            )
            for name in ("Ann", "Bob")
        )
        cls.project = cls.env["project.project"].create(
            {
                "name": "House",
                "allow_task_dependencies": True,
                "allow_milestones": True,
                "privacy_visibility": "employees",
            }
        )
        cls.Task = cls.env["project.task"]

    def task(self, name="Task", start=None, stop=None, **values):
        return self.Task.create(
            {
                "name": name,
                "project_id": self.project.id,
                "user_ids": [Command.set(self.ann.ids)],
                "pan_planned_start": start,
                "date_deadline": stop,
                **values,
            }
        )

    def load(self, group_by="user_ids", domain=None, user=None, period=None, **context):
        Task = self.Task.with_user(user or self.env.user).with_context(**context)
        return Task.pan_gantt_load(
            domain or [("project_id", "=", self.project.id)],
            ["name", "user_ids", "pan_conflict", "pan_blocked_by_ids"],
            *DATES,
            [group_by],
            period or WEEK,
        )

    # ------------------------------------------------------------------------------------------------- dates

    def test_not_after_the_deadline(self):
        task = self.task(start="2030-01-08 08:00:00", stop="2030-01-09 16:00:00")
        with self.assertRaisesRegex(ValidationError, "after its deadline"):
            task.pan_planned_start = "2030-01-10 08:00:00"
        with self.assertRaisesRegex(ValidationError, "after its deadline"):
            task.date_deadline = "2030-01-07 08:00:00"
        task.date_deadline = False
        task.pan_planned_start = "2030-01-10 08:00:00"

    def test_the_calendar_plans_a_task_that_starts_later(self):
        """It offers what has no deadline, and does not show the start."""
        late = self.task(start="2030-01-20 08:00:00")
        early = self.task(start="2030-01-08 08:00:00")
        for task in (late, early):
            task.plan_task_in_calendar({"date_deadline": "2030-01-10 16:00:00"})
        self.assertEqual(late.date_deadline, datetime(2030, 1, 10, 16))
        self.assertFalse(late.pan_planned_start)
        self.assertEqual(early.pan_planned_start, datetime(2030, 1, 8, 8))

    def test_a_customer_sets_the_deadline(self):
        """They do not see the planned start, so it cannot be in their way."""
        customer = mail_new_test_user(
            self.env, "timeline_customer", groups="base.group_portal"
        )
        self.project.write(
            {
                "privacy_visibility": "portal",
                "collaborator_ids": [
                    Command.create({"partner_id": customer.partner_id.id})
                ],
            }
        )
        task = self.task(start="2030-01-08 08:00:00", stop="2030-01-20 16:00:00")
        task.message_subscribe(partner_ids=customer.partner_id.ids)
        theirs = task.with_user(customer)
        theirs.write({"date_deadline": "2030-01-15 16:00:00"})
        self.assertEqual(task.pan_planned_start, datetime(2030, 1, 8, 8))
        theirs.write({"date_deadline": "2030-01-04 16:00:00"})
        self.assertEqual(task.date_deadline, datetime(2030, 1, 4, 16))
        self.assertFalse(task.pan_planned_start)
        internal = self.project.copy(
            {"name": "Internal", "privacy_visibility": "employees"}
        )
        other = self.task(start="2030-01-08 08:00:00", project_id=internal.id)
        with self.assertRaises(AccessError):
            other.with_user(customer).write({"date_deadline": "2030-01-04 16:00:00"})
        self.assertTrue(other.pan_planned_start)

    def test_a_copy_has_no_dates_and_a_template_keeps_both(self):
        task = self.task(start="2030-01-08 08:00:00", stop="2030-01-09 16:00:00")
        copy = task.copy()
        self.assertFalse(copy.pan_planned_start or copy.date_deadline)
        copy = task.with_context(convert_to_template=True).copy()
        self.assertEqual(copy.pan_planned_start, datetime(2030, 1, 8, 8))
        self.assertEqual(copy.date_deadline, datetime(2030, 1, 9, 16))

    def test_the_next_of_a_repeated_task_moves_both(self):
        """As far as the deadline moves, also over the change of the clock."""
        task = self.task(
            start="2030-03-29 08:00:00",
            stop="2030-03-29 16:00:00",
            recurring_task=True,
            repeat_interval=1,
            repeat_unit="week",
            repeat_type="forever",
        )
        task.state = "1_done"
        other = task.recurrence_id.task_ids - task
        self.assertEqual(other.pan_planned_start.date(), date(2030, 4, 5))
        self.assertEqual(
            other.date_deadline - other.pan_planned_start, timedelta(hours=8)
        )

    def test_late(self):
        with freeze_time("2030-01-10 12:00:00"):
            late = self.task(stop="2030-01-09 16:00:00")
            done = self.task(stop="2030-01-09 16:00:00", state="1_done")
            coming = self.task(stop="2030-01-11 16:00:00")
            tasks = late | done | coming
            self.assertEqual(
                tasks.with_env(self.env).mapped("pan_is_late"), [True, False, False]
            )

    # ------------------------------------------------------------------------------------------ dependencies

    def test_a_conflict_is_shown_and_nothing_moves(self):
        first = self.task("Walls", "2030-01-07 08:00:00", "2030-01-08 16:00:00")
        second = self.task(
            "Roof",
            "2030-01-09 08:00:00",
            "2030-01-10 16:00:00",
            depend_on_ids=[Command.set(first.ids)],
        )
        self.assertFalse(second.pan_conflict)
        self.assertEqual(second.pan_blocked_by_ids, first)
        first.pan_gantt_write({"date_deadline": "2030-01-09 16:00:00"}, {})
        self.assertEqual(second.pan_conflict, "Starts before Walls is done")
        self.assertEqual(second.pan_planned_start, datetime(2030, 1, 9, 8))
        first.state = "1_done"
        self.assertFalse(second.pan_conflict or second.pan_blocked_by_ids)

    def test_no_dependencies_in_the_project_no_conflict(self):
        first = self.task("Walls", "2030-01-07 08:00:00", "2030-01-09 16:00:00")
        second = self.task(
            "Roof",
            "2030-01-08 08:00:00",
            "2030-01-10 16:00:00",
            depend_on_ids=[Command.set(first.ids)],
        )
        self.assertTrue(second.pan_conflict)
        self.project.allow_task_dependencies = False
        self.assertFalse(second.pan_conflict or second.pan_blocked_by_ids)

    def test_a_conflict_does_not_tell_the_name_of_a_hidden_task(self):
        hidden = self.env["project.project"].create(
            {
                "name": "Hidden",
                "privacy_visibility": "followers",
                "allow_task_dependencies": True,
            }
        )
        first = self.task(
            "Secret",
            "2030-01-07 08:00:00",
            "2030-01-09 16:00:00",
            project_id=hidden.id,
            user_ids=False,
        )
        second = self.task(
            "Roof",
            "2030-01-08 08:00:00",
            "2030-01-10 16:00:00",
            depend_on_ids=[Command.set(first.ids)],
        )
        self.assertIn("Secret", second.pan_conflict)
        self.env.invalidate_all()
        (seen,) = self.load(user=self.ann)["records"]
        self.assertEqual(
            seen["pan_conflict"], "Starts before a task it waits for is done"
        )
        self.assertEqual(seen["pan_blocked_by_ids"], [])
        self.assertEqual(second.with_user(self.ann).pan_conflict, seen["pan_conflict"])

    def test_the_form_says_it_before_saving(self):
        first = self.task("Walls", "2030-01-07 08:00:00", "2030-01-09 16:00:00")
        second = self.task(
            "Roof",
            "2030-01-10 08:00:00",
            "2030-01-11 16:00:00",
            depend_on_ids=[Command.set(first.ids)],
        )
        with Form(second) as form:
            self.assertFalse(form.pan_conflict)
            form.pan_planned_start = "2030-01-08 08:00:00"
            self.assertEqual(form.pan_conflict, "Starts before Walls is done")

    def test_a_hidden_task_is_a_conflict_whatever_was_read_before(self):
        hidden = self.project.copy(
            {"name": "Hidden", "privacy_visibility": "followers"}
        )
        first = self.task(
            "Secret",
            "2030-01-07 08:00:00",
            "2030-01-09 16:00:00",
            project_id=hidden.id,
            user_ids=False,
        )
        second = self.task(
            "Roof",
            "2030-01-08 08:00:00",
            "2030-01-10 16:00:00",
            depend_on_ids=[Command.set(first.ids)],
        )
        self.env.invalidate_all()
        # As the form reads them.
        (seen,) = second.with_user(self.ann).read(["depend_on_ids", "pan_conflict"])
        self.assertEqual(seen["depend_on_ids"], [])
        self.assertEqual(
            seen["pan_conflict"], "Starts before a task it waits for is done"
        )

    # ---------------------------------------------------------------------------------------------- timeline

    def test_rows_are_the_people_of_projects(self):
        self.task(start="2030-01-08 08:00:00", stop="2030-01-09 16:00:00")
        employee = mail_new_test_user(
            self.env, "timeline_cas", groups="base.group_user", name="Cas"
        )
        company = self.env["res.company"].create({"name": "Other"})
        other = mail_new_test_user(
            self.env,
            "timeline_dirk",
            groups="project.group_project_user",
            name="Dirk",
            company_id=company.id,
            company_ids=[Command.set(company.ids)],
        )
        rows = self.load(user=self.ann)["rows"]
        self.assertEqual(rows[0], {"id": False, "name": "Unassigned"})
        ids = [row["id"] for row in rows]
        self.assertTrue({self.ann.id, self.bob.id} <= set(ids))
        self.assertFalse({employee.id, other.id} & set(ids))
        # A search about people shows only those.
        rows = self.load(domain=[("user_ids", "in", self.ann.ids)])["rows"]
        self.assertEqual([row["id"] for row in rows], [False, self.ann.id])

    def test_rows_of_projects_have_open_tasks(self):
        done = self.env["project.project"].create({"name": "Done"})
        self.task(project_id=done.id, state="1_done")
        self.task()
        domain = [("project_id", "in", (done | self.project).ids)]
        rows = self.load("project_id", domain)["rows"]
        self.assertEqual(rows, [{"id": self.project.id, "name": "House"}])

    def test_hours_and_closed_days_of_the_row(self):
        info = self.load()["info"][self.ann.id]
        self.assertEqual(info["capacity"], 40)
        weekend = (datetime(2030, 1, 11, 23), datetime(2030, 1, 13, 23), False)
        self.assertEqual(info["unavailable"], [weekend])
        # In the week the clock changes a day is shorter and the hours are the same.
        info = self.load(
            period={
                "start": "2030-03-24 23:00:00",
                "stop": "2030-03-31 22:00:00",
                "first_day": "2030-03-25",
                "last_day": "2030-03-31",
                "scale": "week",
            }
        )["info"][self.ann.id]
        self.assertEqual(info["capacity"], 40)
        weekend = (datetime(2030, 3, 29, 23), datetime(2030, 3, 31, 22), False)
        self.assertEqual(info["unavailable"], [weekend])

    def test_leave_is_grey_and_says_no_reason(self):
        resource = self.env["resource.resource"].create(
            {"name": "Ann", "user_id": self.ann.id}
        )
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Surgery",
                "resource_id": resource.id,
                "calendar_id": resource.calendar_id.id,
                "date_from": "2030-01-08 07:00:00",
                "date_to": "2030-01-08 16:00:00",
            }
        )
        info = self.load(user=self.bob)["info"][self.ann.id]
        self.assertEqual(info["capacity"], 32)
        self.assertEqual(
            [closed for closed in info["unavailable"] if closed[2]],
            [(datetime(2030, 1, 7, 23), datetime(2030, 1, 8, 23), "Time Off")],
        )

    def test_choosing_an_unplanned_task(self):
        spot = {
            "pan_planned_start": "2030-01-08 08:00:00",
            "date_deadline": "2030-01-08 16:00:00",
            "user_ids": [Command.link(self.bob.id)],
        }
        free = self.task(user_ids=False)
        free.with_user(self.bob).pan_gantt_plan(spot, *DATES)
        self.assertEqual(free.date_deadline, datetime(2030, 1, 8, 16))
        self.assertEqual(free.user_ids, self.bob)
        # What was promised for later stays, what has passed does not.
        promised = self.task(stop="2030-01-20 16:00:00")
        promised.pan_gantt_plan(spot, *DATES)
        self.assertEqual(promised.pan_planned_start, datetime(2030, 1, 8, 8))
        self.assertEqual(promised.date_deadline, datetime(2030, 1, 20, 16))
        self.assertEqual(promised.user_ids, self.ann | self.bob)
        passed = self.task(stop="2030-01-02 16:00:00")
        passed.pan_gantt_plan(spot, *DATES)
        self.assertEqual(passed.date_deadline, datetime(2030, 1, 8, 16))
        # Somebody else planned it on another screen.
        with self.assertRaisesRegex(UserError, "Somebody changed this"):
            free.pan_gantt_plan(spot, *DATES)

    def test_another_screen_gave_it_to_somebody_else(self):
        task = self.task(start="2030-01-08 08:00:00", stop="2030-01-09 16:00:00")
        seen = {
            "pan_planned_start": "2030-01-08 08:00:00",
            "date_deadline": "2030-01-09 16:00:00",
            "user_ids": self.ann.ids,
        }
        task.user_ids = self.bob
        with self.assertRaisesRegex(UserError, "Somebody changed this"):
            task.pan_gantt_write({"pan_planned_start": "2030-01-08 10:00:00"}, seen)

    def test_milestones(self):
        other = self.env["project.project"].create(
            {"name": "Garden", "allow_milestones": True}
        )
        off = self.env["project.project"].create(
            {"name": "Shed", "allow_milestones": False}
        )
        with freeze_time("2030-01-09 12:00:00"):
            self.env["project.milestone"].create(
                [
                    {
                        "name": "Keys",
                        "deadline": date(2030, 1, 11),
                        "project_id": self.project.id,
                    },
                    {
                        "name": "Permit",
                        "deadline": date(2030, 1, 8),
                        "project_id": self.project.id,
                    },
                    {
                        "name": "Trees",
                        "deadline": date(2030, 1, 8),
                        "project_id": other.id,
                        "is_reached": True,
                    },
                    {
                        "name": "Later",
                        "deadline": date(2030, 2, 8),
                        "project_id": self.project.id,
                    },
                    {
                        "name": "Off",
                        "deadline": date(2030, 1, 8),
                        "project_id": off.id,
                    },
                ]
            )
            self.env.invalidate_all()
            marks = self.load(default_project_id=self.project.id)["marks"]
            self.assertEqual(
                [(mark["name"], mark["danger"], "row" in mark) for mark in marks],
                [("Permit", True, False), ("Keys", False, False)],
            )
            rows = {
                mark["name"]: (mark["row"], mark["done"])
                for mark in self.load("project_id")["marks"]
            }
            self.assertEqual(rows["Permit"], (self.project.id, False))
            self.assertEqual(rows["Trees"], (other.id, True))
            self.assertNotIn("Off", rows)
            # Of all projects together nobody can tell whose milestone it is.
            self.assertEqual(self.load()["marks"], [])

    # ------------------------------------------------------------------------------------------------- views

    def test_the_timeline_is_where_the_other_views_are(self):
        for action, first in (
            ("project.act_project_project_2_project_task_all", "kanban"),
            ("project.action_view_all_task", "list"),
            ("project.action_view_my_task", "kanban"),
        ):
            modes = [mode for __, mode in self.env.ref(action).views]
            # Nothing on Odoo's own action that stays after this module is gone.
            self.assertNotIn("pan_gantt", self.env.ref(action).view_mode)
            self.assertEqual(modes[0], first)
            self.assertEqual(modes.index("pan_gantt"), modes.index("calendar") + 1)

    def test_a_task_is_not_deleted_from_the_timeline(self):
        """Who takes a task off the plan does not want to lose the task."""
        for name in ("", "_project", "_my"):
            view = self.env.ref(f"pan_project_timeline.project_task_gantt{name}")
            arch = etree.fromstring(self.Task.get_view(view.id, "pan_gantt")["arch"])
            self.assertEqual(arch.get("delete"), "0")

    def test_the_form_has_the_planned_start_and_the_hours(self):
        arch = etree.fromstring(
            self.Task.get_view(self.env.ref("project.view_task_form2").id)["arch"]
        )
        hours = arch.xpath("//group//field[@name='allocated_hours']")
        self.assertTrue(any(not node.get("invisible") for node in hours))
        with Form(self.Task.with_context(default_project_id=self.project.id)) as form:
            form.name = "New"
            form.pan_planned_start = "2030-01-08 08:00:00"
            form.date_deadline = "2030-01-09 08:00:00"
        self.assertEqual(form.record.pan_planned_start, datetime(2030, 1, 8, 8))
