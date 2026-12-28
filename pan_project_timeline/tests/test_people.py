# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from lxml import etree

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.fields import Command
from odoo.tests import TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval

from .test_project_timeline import DATES


@tagged("post_install", "-at_install")
class TestPeople(TransactionCase):
    """A task and the days its people work, and do not. All in Amsterdam: 8:00 is 7:00 in UTC in winter."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.tz = "Europe/Amsterdam"
        cls.env.user.lang = "en_US"
        cls.calendar = cls.env["resource.calendar"].create(
            {"name": "40 hours", "tz": "Europe/Amsterdam"}
        )
        cls.ann, cls.bob = (
            mail_new_test_user(
                cls.env,
                f"people_{name}",
                groups="project.group_project_user",
                name=name,
                tz="Europe/Amsterdam",
            )
            for name in ("Ann", "Bob")
        )
        cls.of_ann, cls.of_bob = cls.env["resource.resource"].create(
            [
                {
                    "name": user.name,
                    "user_id": user.id,
                    "calendar_id": cls.calendar.id,
                    "tz": "Europe/Amsterdam",
                }
                for user in (cls.ann, cls.bob)
            ]
        )
        cls.project = cls.env["project.project"].create(
            {"name": "House", "privacy_visibility": "employees"}
        )

    def task(self, start=None, stop=None, users=None, **values):
        return self.env["project.task"].create(
            {
                "name": "Task",
                "project_id": self.project.id,
                "user_ids": [Command.set((users or self.ann).ids)],
                "pan_planned_start": start,
                "date_deadline": stop,
                **values,
            }
        )

    def leave(self, resource, first, last, **values):
        return self.env["resource.calendar.leaves"].create(
            {
                "name": "Surgery",
                "resource_id": resource.id,
                "calendar_id": self.calendar.id,
                "date_from": f"{first} 07:00:00",
                "date_to": f"{last} 16:00:00",
                **values,
            }
        )

    # ------------------------------------------------------------------------------------------------- leave

    def test_a_task_over_leave_says_so_and_not_why(self):
        self.leave(self.of_ann, "2030-01-08", "2030-01-09")
        task = self.task("2030-01-07 08:00:00", "2030-01-08 16:00:00")
        self.assertEqual(task.pan_on_leave, "01/08/2030 - 01/09/2030")
        arch = etree.fromstring(
            self.env.ref("pan_project_timeline.project_task_gantt").arch
        )
        self.assertIn("pan_on_leave", [node.get("name") for node in arch.iter("field")])
        looks = {"pan_conflict": False, "pan_on_leave": task.pan_on_leave}
        self.assertTrue(safe_eval(arch.get("warning"), looks))
        # Of more people the name is there too.
        task.user_ids |= self.bob
        self.assertEqual(task.pan_on_leave, "Ann: 01/08/2030 - 01/09/2030")
        self.leave(self.of_bob, "2030-01-08", "2030-01-08")
        self.env.invalidate_all()
        self.assertEqual(
            task.pan_on_leave, "Ann: 01/08/2030 - 01/09/2030; Bob: 01/08/2030"
        )
        # Nobody is told of leave that is not in the way, or of a task that is done.
        after = self.task("2030-01-10 08:00:00", "2030-01-11 16:00:00")
        self.assertFalse(after.pan_on_leave)
        task.state = "1_done"
        self.assertFalse(task.pan_on_leave)

    def test_a_closing_day_is_nobodys_leave(self):
        self.leave(self.of_ann.browse(), "2030-01-08", "2030-01-08")
        self.leave(self.of_ann, "2030-01-09", "2030-01-09", time_type="other")
        task = self.task("2030-01-07 08:00:00", "2030-01-10 16:00:00")
        self.assertFalse(task.pan_on_leave)

    def test_who_reads_of_leave(self):
        """Who may read the absence itself, by the rules of Odoo and the apps that are there."""
        leave = self.leave(self.of_ann, "2030-01-08", "2030-01-08")
        task = self.task("2030-01-08 08:00:00", "2030-01-08 16:00:00")
        customer = mail_new_test_user(
            self.env, "people_portal", groups="base.group_portal"
        )
        self.assertFalse(task.with_user(customer).sudo().pan_on_leave)
        self.assertEqual(task.with_user(self.ann).pan_on_leave, "01/08/2030")
        sees = self.env["resource.calendar.leaves"].with_user(self.bob)
        self.assertEqual(
            bool(task.with_user(self.bob).pan_on_leave),
            bool(sees.search([("id", "=", leave.id)])),
        )
        self.env["ir.rule"].create(
            {
                "name": "Nobody",
                "model_id": self.env["ir.model"]._get_id("resource.calendar.leaves"),
                "domain_force": "[('resource_id', '=', False)]",
            }
        )
        self.env.invalidate_all()
        self.assertFalse(task.with_user(self.bob).pan_on_leave)

    # ------------------------------------------------------------------------------------------------- hours

    def plan(self, day, amount, users=None, scale="week", hour=8, **values):
        """What a task gets on an empty spot of 9:00 to 17:00."""
        task = self.task(users=users, allocated_hours=amount, **values)
        task.with_context(pan_gantt_scale=scale).pan_gantt_plan(
            {
                "pan_planned_start": f"{day} {hour:02}:00:00",
                "date_deadline": f"{day} 16:00:00",
            },
            *DATES,
        )
        self.assertEqual(str(task.pan_planned_start), f"{day} {hour:02}:00:00")
        return str(task.date_deadline)

    def test_as_many_days_as_the_hours_need(self):
        self.assertEqual(self.plan("2030-01-08", 0), "2030-01-08 16:00:00")
        self.assertEqual(self.plan("2030-01-08", 8), "2030-01-08 16:00:00")
        self.assertEqual(self.plan("2030-01-08", 9), "2030-01-09 16:00:00")
        self.assertEqual(self.plan("2030-01-08", 16), "2030-01-09 16:00:00")
        # Over a weekend, and from one.
        self.assertEqual(self.plan("2030-01-10", 24), "2030-01-14 16:00:00")
        self.assertEqual(self.plan("2030-01-12", 16), "2030-01-15 16:00:00")

    def test_the_days_off_are_left_out(self):
        self.leave(self.of_ann, "2030-01-09", "2030-01-10")
        self.leave(self.of_ann.browse(), "2030-01-11", "2030-01-11")
        self.assertEqual(self.plan("2030-01-08", 16), "2030-01-14 16:00:00")
        self.assertEqual(self.plan("2030-01-08", 16, self.bob), "2030-01-09 16:00:00")
        # Somebody without a calendar of their own works by that of the company.
        cas = mail_new_test_user(self.env, "people_cas", tz="Europe/Amsterdam")
        self.env.company.resource_calendar_id = self.calendar
        self.assertEqual(self.plan("2030-01-08", 16, cas), "2030-01-09 16:00:00")

    def test_a_short_week(self):
        """Mornings only: four hours a day."""
        mornings = self.env["resource.calendar"].create(
            {
                "name": "Mornings",
                "tz": "Europe/Amsterdam",
                "hours_per_day": 4,
                "attendance_ids": [
                    Command.clear(),
                    *(
                        Command.create(
                            {
                                "name": "Morning",
                                "dayofweek": str(day),
                                "hour_from": 8,
                                "hour_to": 12,
                                "day_period": "morning",
                            }
                        )
                        for day in range(5)
                    ),
                ],
            }
        )
        self.of_ann.calendar_id = mornings
        self.assertEqual(self.plan("2030-01-08", 12), "2030-01-10 11:00:00")

    def test_two_people_share_the_hours(self):
        both = self.ann | self.bob
        self.assertEqual(self.plan("2030-01-08", 16, both), "2030-01-08 16:00:00")
        self.assertEqual(self.plan("2030-01-08", 32, both), "2030-01-09 16:00:00")
        # Who comes along on the row counts, before it is saved.
        task = self.task(allocated_hours=32)
        task.pan_gantt_plan(
            {
                "pan_planned_start": "2030-01-08 08:00:00",
                "date_deadline": "2030-01-08 16:00:00",
                "user_ids": [Command.link(self.bob.id)],
            },
            *DATES,
        )
        self.assertEqual(task.user_ids, both)
        self.assertEqual(str(task.date_deadline), "2030-01-09 16:00:00")

    def test_what_somebody_says_stays(self):
        """An end that was drawn, and a deadline that was promised."""
        task = self.task(allocated_hours=16)
        task.pan_gantt_plan(
            {
                "pan_planned_start": "2030-01-08 08:00:00",
                "date_deadline": "2030-01-10 16:00:00",
            },
            *DATES,
        )
        self.assertEqual(str(task.date_deadline), "2030-01-10 16:00:00")
        self.assertEqual(
            self.plan("2030-01-08", 40, stop="2030-01-09 16:00:00"),
            "2030-01-09 16:00:00",
        )

    def test_on_one_day_the_hours_count_from_the_spot(self):
        """At 14:00 three hours are left of that day; in a week the spot is the day."""
        self.assertEqual(
            self.plan("2030-01-08", 16, scale="day", hour=13), "2030-01-10 16:00:00"
        )
        self.assertEqual(
            self.plan("2030-01-08", 16, scale="month", hour=13), "2030-01-09 16:00:00"
        )

    def test_hours_over_the_change_of_the_clock(self):
        """17:00 is 16:00 in UTC in winter and 15:00 in summer."""
        self.assertEqual(self.plan("2030-03-29", 16), "2030-04-01 15:00:00")
        self.assertEqual(self.plan("2030-10-25", 16, hour=7), "2030-10-28 16:00:00")
        self.leave(self.of_ann, "2030-04-01", "2030-04-02")
        task = self.task("2030-03-29 08:00:00", "2030-04-01 15:00:00")
        self.assertEqual(task.pan_on_leave, "04/01/2030 - 04/02/2030")

    def test_who_works_when_they_like(self):
        """Their hours are on no day, so those of the company count; without any the spot stays."""
        self.env.company.resource_calendar_id = self.calendar
        self.of_ann.calendar_id = False
        self.of_ann.company_id = self.env.company
        self.assertEqual(self.plan("2030-01-08", 16), "2030-01-09 16:00:00")
