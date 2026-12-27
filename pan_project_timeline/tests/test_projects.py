# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import date

from lxml import etree

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import TransactionCase, freeze_time, tagged

DATES = ("date_start", "date")
YEAR = {
    "start": "2029-12-31 23:00:00",
    "stop": "2030-12-31 23:00:00",
    "first_day": "2030-01-01",
    "last_day": "2030-12-31",
}


@tagged("post_install", "-at_install")
class TestProjects(TransactionCase):
    """Projects on a timeline."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.tz = "Europe/Amsterdam"
        cls.ann, cls.bob = (
            mail_new_test_user(
                cls.env,
                f"projects_{name}",
                groups=f"project.group_project_{group}",
                name=name,
                tz="Europe/Amsterdam",
            )
            for name, group in (("Ann", "manager"), ("Bob", "user"))
        )
        cls.project = cls.make("House")

    @classmethod
    def make(cls, name, start="2030-02-01", stop="2030-04-30", **values):
        return cls.env["project.project"].create(
            {
                "name": name,
                "date_start": start,
                "date": stop,
                "user_id": cls.ann.id,
                "allow_milestones": True,
                "privacy_visibility": "employees",
                **values,
            }
        )

    def load(self, projects, *group_by, user=None):
        Project = self.env["project.project"].with_user(user or self.ann)
        return Project.pan_gantt_load(
            [("id", "in", projects.ids)],
            ["name", "pan_progress", "pan_is_late"],
            *DATES,
            list(group_by or ("user_id",)),
            YEAR,
        )

    def test_rows_per_manager(self):
        free = self.make("Garden", False, False, user_id=self.bob.id)
        data = self.load(self.project | free, user=self.bob)
        self.assertEqual(
            data["rows"],
            [
                {"id": False, "name": "Unassigned"},
                {"id": self.ann.id, "name": "Ann"},
                {"id": self.bob.id, "name": "Bob"},
            ],
        )
        self.assertEqual([one["id"] for one in data["records"]], self.project.ids)
        self.assertIn("avatar", data["info"][self.ann.id]["image"])

    def test_progress_and_late(self):
        Task = self.env["project.task"]
        tasks = Task.create(
            [{"name": n, "project_id": self.project.id} for n in "abcd"]
        )
        tasks[0].state = "1_done"
        self.assertEqual(self.project.pan_progress, 25)
        with freeze_time("2030-04-30 12:00:00"):
            self.env.invalidate_all()
            self.assertFalse(self.project.pan_is_late)
        with freeze_time("2030-05-01 12:00:00"):
            self.env.invalidate_all()
            self.assertTrue(self.project.pan_is_late)
            self.assertTrue(self.project.with_user(self.bob).pan_is_late)
            self.project.last_update_status = "done"
            self.env.invalidate_all()
            self.assertFalse(self.project.pan_is_late)
            other = self.make("Shed")
            self.assertTrue(other.pan_is_late)
            Task.create({"name": "e", "project_id": other.id, "state": "1_done"})
            self.env.invalidate_all()
            self.assertFalse(other.pan_is_late)
            folded = self.env["project.project.stage"].create(
                {"name": "Over", "fold": True}
            )
            self.assertFalse(self.make("Barn", stage_id=folded.id).pan_is_late)

    def test_milestones_on_the_row(self):
        other = self.make("Shed", user_id=False)
        off = self.make("Off", allow_milestones=False)
        later = self.make("Later", "2031-01-01", "2031-02-01")
        projects = self.project | other | off | later
        self.env["project.milestone"].create(
            [
                {"name": "Keys", "deadline": "2030-03-01", "project_id": project.id}
                for project in projects
            ]
        )

        def marks(*group_by):
            return {
                (mark["name"], mark["row"])
                for mark in self.load(projects, *group_by)["marks"]
            }

        self.assertEqual(
            marks("user_id"), {("House: Keys", self.ann.id), ("Shed: Keys", False)}
        )
        tags = self.env["project.tags"].create([{"name": "a"}, {"name": "b"}])
        self.project.tag_ids = tags
        self.assertEqual(
            marks("tag_ids"),
            {("House: Keys", tags[0].id), ("House: Keys", tags[1].id)}
            | {("Shed: Keys", False)},
        )
        self.assertEqual(marks("partner_id", "user_id"), set())

    def test_who_drags(self):
        vals = {"date_start": "2030-02-08", "date": "2030-05-07"}
        seen = {"date_start": "2030-02-01", "date": "2030-04-30"}
        with self.assertRaises(AccessError):
            self.project.with_user(self.bob).pan_gantt_write(vals, seen)
        self.project.with_user(self.ann).pan_gantt_write(vals, seen)
        self.assertEqual(self.project.date, date(2030, 5, 7))
        with self.assertRaisesRegex(UserError, "Somebody changed this"):
            self.project.with_user(self.ann).pan_gantt_write(vals, seen)
        view = self.env.ref("pan_project_timeline.project_project_gantt")
        for user, edit in ((self.ann, None), (self.bob, "False")):
            Project = self.env["project.project"].with_user(user)
            arch = etree.fromstring(Project.get_view(view.id, "pan_gantt")["arch"])
            self.assertEqual(arch.get("edit"), edit)
            self.assertEqual(arch.get("delete"), "0")

    def test_in_the_view_switcher(self):
        for name in ("open_view_project_all", "open_view_project_all_group_stage"):
            action = self.env.ref(f"project.{name}")
            modes = [mode for __, mode in action.views]
            self.assertEqual(modes[:4], ["kanban", "list", "pan_gantt", "form"])
            # Nothing on Odoo's own action that stays after this module is gone.
            self.assertNotIn("pan_gantt", action.view_mode)

    def test_the_deadline_of_the_project_on_its_tasks(self):
        self.env["project.milestone"].create(
            {
                "name": "Keys",
                "deadline": "2030-03-01",
                "project_id": self.project.id,
            }
        )

        def marks(group_by, **context):
            Task = self.env["project.task"].with_user(self.bob)
            return Task.with_context(**context).pan_gantt_load(
                [("project_id", "=", self.project.id)],
                ["name"],
                "pan_planned_start",
                "date_deadline",
                [group_by],
                YEAR,
            )["marks"]

        with freeze_time("2030-05-01 12:00:00"):
            self.env.invalidate_all()
            own = marks("user_ids", default_project_id=self.project.id)
            self.assertEqual(
                own,
                [
                    {
                        "at": "2030-03-01",
                        "name": "Keys",
                        "danger": True,
                        "done": False,
                    },
                    {
                        "at": "2030-04-30",
                        "name": "Project Deadline",
                        "danger": True,
                        "done": False,
                    },
                ],
            )
            rows = {(mark["name"], mark["row"]) for mark in marks("project_id")}
            self.assertLessEqual(
                {("Keys", self.project.id), ("Project Deadline", self.project.id)}, rows
            )
            self.assertEqual(marks("user_ids"), [])

    def test_lines_only_where_the_project_has_them(self):
        first, second = self.env["project.task"].create(
            [{"name": name, "project_id": self.project.id} for name in "ab"]
        )
        vals = {"depend_on_ids": [Command.link(first.id)]}
        with self.assertRaisesRegex(UserError, "Task Dependencies are off"):
            second.with_user(self.bob).pan_gantt_write(vals, {})
        self.project.allow_task_dependencies = True
        second.with_user(self.bob).pan_gantt_write(vals, {})
        self.assertEqual(second.depend_on_ids, first)

    def test_assignees_in_the_details(self):
        both = self.ann | self.bob
        task = self.env["project.task"].create(
            {
                "name": "a",
                "project_id": self.project.id,
                "user_ids": [Command.set(both.ids)],
            }
        )
        self.assertEqual(task.with_user(self.bob).pan_assignees, "Ann and Bob")
        task.user_ids = self.bob
        self.assertEqual(task.with_user(self.bob).pan_assignees, "Bob")
        task.user_ids = False
        self.assertFalse(task.with_user(self.bob).pan_assignees)
