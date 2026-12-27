# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Command
from odoo.tests import tagged

from .test_people import TestPeople

START, STOP = "pan_planned_start", "date_deadline"


@tagged("post_install", "-at_install")
class TestAfter(TestPeople):
    """What waits for a task moves along. 8:00 to 17:00 in Amsterdam is 7:00 to 16:00 in UTC in winter, and January 7th
    2030 is a Monday."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project.allow_task_dependencies = True

    def after(self, start, stop, *before, users=None, **values):
        return self.task(
            f"2030-01-{start}:00:00",
            stop and f"2030-01-{stop}:00:00",
            users=users,
            depend_on_ids=[Command.set([task.id for task in before])],
            **values,
        )

    def times(self, task):
        return tuple(str(task[name] or "")[8:13] for name in (START, STOP))

    def drag(self, task, stop, user=None):
        """Make a task longer on the timeline, and what the server offers then."""
        task = task.with_user(user or self.env.user)
        vals = {STOP: f"2030-01-{stop}:00:00"}
        task.pan_gantt_write(vals, {})
        return task._pan_gantt_after(vals)

    def move(self, task, stop, user=None):
        offer = self.drag(task, stop, user)
        return task.with_user(user or self.env.user).pan_move_after(*offer["args"])

    def test_a_chain_moves_no_further_than_needed(self):
        walls = self.after("07 07", "08 16")
        roof = self.after("09 07", "10 16", walls)
        paint = self.after("11 07", "11 16", roof)
        garden = self.after("30 07", "30 16", roof)
        beside = self.after("09 07", "09 16")
        ids = self.move(walls, "09 16")
        self.assertEqual(ids, [roof.id, paint.id])
        self.assertEqual(self.times(roof), ("10 07", "11 16"))
        # Over the weekend.
        self.assertEqual(self.times(paint), ("14 07", "14 16"))
        self.assertEqual(self.times(garden), ("30 07", "30 16"))
        self.assertEqual(self.times(beside), ("09 07", "09 16"))

    def test_nothing_moves_before_somebody_says_so(self):
        walls = self.after("07 07", "08 16")
        roof = self.after("09 07", "10 16", walls)
        offer = self.drag(walls, "09 16")
        self.assertEqual(self.times(roof), ("09 07", "10 16"))
        self.assertIn(roof.display_name, offer["message"])
        self.assertIn("deadlines move along", offer["message"])

    def test_nothing_is_offered_when_nothing_is_in_the_way(self):
        walls = self.after("07 07", "08 16")
        roof = self.after("09 07", "10 16", walls)
        self.assertFalse(self.drag(walls, "09 07"))
        self.assertFalse(walls._pan_gantt_after({"user_ids": [Command.clear()]}))
        # What is earlier than it could be does not go back.
        self.assertFalse(self.drag(walls, "07 16"))
        self.assertEqual(self.times(roof), ("09 07", "10 16"))

    def test_it_keeps_its_hours_and_skips_days_off(self):
        self.leave(self.of_ann, "2030-01-10", "2030-01-10")
        walls = self.after("07 07", "08 11", users=self.bob)
        roof = self.after("08 11", "09 11", walls)
        # 12:00 to 17:00 on Wednesday with an hour for lunch, and the rest on Friday, as Thursday is off.
        self.move(walls, "09 11")
        self.assertEqual(self.times(roof), ("09 12", "11 11"))

    def test_two_people_start_together(self):
        self.leave(self.of_bob, "2030-01-10", "2030-01-10")
        walls = self.after("07 07", "08 16")
        roof = self.after("09 07", "09 16", walls, users=self.ann | self.bob)
        self.move(walls, "09 16")
        self.assertEqual(self.times(roof), ("11 07", "11 16"))

    def test_work_in_nobodys_hours_stays_as_long(self):
        walls = self.after("07 07", "11 16")
        party = self.after("12 10", "12 14", walls)
        self.move(walls, "12 16")
        self.assertEqual(self.times(party), ("14 07", "14 11"))

    def test_a_task_of_nobody_goes_by_the_company(self):
        calendar = self.env.company.resource_calendar_id
        calendar.tz = "Europe/Amsterdam"
        self.env.user.tz = "Europe/Amsterdam"
        walls = self.after("07 07", "10 16")
        roof = self.after("11 07", "11 16", walls, user_ids=False)
        self.move(walls, "11 16")
        self.assertEqual(self.times(roof), ("14 07", "14 16"))

    def test_flexible_hours_go_by_the_company(self):
        self.env.company.resource_calendar_id.tz = "Europe/Amsterdam"
        self.of_ann.resource_id.calendar_id = False
        self.assertTrue(self.of_ann.resource_id._is_flexible())
        walls = self.after("07 07", "10 16")
        roof = self.after("11 07", "11 16", walls)
        self.move(walls, "11 16")
        self.assertEqual(self.times(roof), ("14 07", "14 16"))

    def test_the_clock_on_the_wall(self):
        """It changes on March 31st: 8:00 is 6:00 in UTC from then on."""
        walls = self.task("2030-03-28 07:00:00", "2030-03-28 16:00:00")
        roof = self.task(
            "2030-03-29 07:00:00",
            "2030-03-29 16:00:00",
            depend_on_ids=[Command.set(walls.ids)],
        )
        vals = {STOP: "2030-03-29 16:00:00"}
        walls.pan_gantt_write(vals, {})
        walls.pan_move_after(*walls._pan_gantt_after(vals)["args"])
        self.assertEqual(str(roof[START]), "2030-04-01 06:00:00")
        self.assertEqual(str(roof[STOP]), "2030-04-01 15:00:00")

    def test_it_waits_for_the_last_one(self):
        walls = self.after("07 07", "08 16")
        permit = self.after("07 07", "10 16")
        roof = self.after("09 07", "09 16", walls, permit)
        self.move(walls, "09 16")
        self.assertEqual(self.times(roof), ("11 07", "11 16"))

    def test_done_or_without_dependencies(self):
        walls = self.after("07 07", "08 16")
        roof = self.after("09 07", "09 16", walls, state="1_done")
        self.after("09 07", "09 16", roof)
        self.assertFalse(self.drag(walls, "10 16"))
        roof.state = "01_in_progress"
        self.assertTrue(self.drag(walls, "10 16"))
        self.project.allow_task_dependencies = False
        self.assertFalse(self.drag(walls, "10 16"))

    def test_without_an_end(self):
        walls = self.after("07 07", "08 16")
        roof = self.after("09 07", False, walls)
        self.move(walls, "09 16")
        self.assertEqual(self.times(roof), ("10 07", ""))

    def test_a_circle_ends(self):
        """Odoo refuses one, but two people at once can make it."""
        walls = self.after("07 07", "08 16")
        roof = self.after("09 07", "09 16", walls)
        paint = self.after("10 07", "10 16", roof)
        self.env.flush_all()
        self.env.cr.execute(
            "INSERT INTO task_dependencies_rel (task_id, depends_on_id) VALUES (%s, %s)",
            [roof.id, paint.id],
        )
        self.env.invalidate_all()
        self.assertFalse(self.drag(walls, "10 16"))
        self.env.cr.execute(
            "UPDATE task_dependencies_rel SET task_id = %s WHERE task_id = %s AND depends_on_id = %s",
            [walls.id, roof.id, paint.id],
        )
        self.env.invalidate_all()
        self.assertEqual(self.move(walls, "10 16"), [roof.id, paint.id])

    def test_who_may_move_what(self):
        hidden = self.env["project.project"].create(
            {
                "name": "Hidden",
                "privacy_visibility": "followers",
                "allow_task_dependencies": True,
            }
        )
        walls = self.after("07 07", "08 16")
        roof = self.after("09 07", "09 16", walls)
        secret = self.after(
            "09 07", "09 16", walls, name="Secret", project_id=hidden.id, user_ids=False
        )
        self.env.flush_all()
        offer = self.drag(walls, "09 16", self.bob)
        self.assertNotIn("Secret", offer["message"])
        self.assertIn("1 more", offer["message"])
        self.assertEqual([move[0] for move in offer["args"][0]], roof.ids)
        walls.with_user(self.bob).pan_move_after(*offer["args"])
        self.assertEqual(self.times(secret), ("09 07", "09 16"))
        eve = mail_new_test_user(self.env, "after_eve", groups="base.group_user")
        with self.assertRaises(AccessError):
            walls.with_user(eve).pan_move_after(*offer["args"])

    def test_work_orders_say_when(self):
        """With OCA's fieldservice_project, which is not here."""
        walls = self.after("07 07", "08 16")
        roof = self.after("09 07", "09 16", walls)
        paint = self.after("10 07", "10 16", roof)

        def has_orders(tasks):
            for task in tasks:
                task.pan_has_orders = task.id == roof.id

        self.patch(type(roof), "_compute_pan_has_orders", has_orders)
        self.env.invalidate_all()
        offer = self.drag(walls, "09 16")
        self.assertIn("stay", offer["message"])
        self.assertNotIn("method", offer)
        self.assertEqual(self.times(roof), ("09 07", "09 16"))
        self.assertEqual(self.times(paint), ("10 07", "10 16"))

    def test_refused_when_somebody_changed_it_meanwhile(self):
        walls = self.after("07 07", "08 16")
        roof = self.after("09 07", "09 16", walls)
        paint = self.after("10 07", "10 16", roof)
        for change in (
            lambda: paint.write({START: "2030-01-10 09:00:00"}),
            lambda: roof.write({"state": "1_done"}),
            lambda: roof.write({"user_ids": [Command.clear()], "state": "1_done"}),
            lambda: walls.write({STOP: "2030-01-08 16:00:00"}),
            lambda: self.leave(self.of_ann, "2030-01-10", "2030-01-10"),
        ):
            with self.subTest(), self.env.cr.savepoint() as savepoint:
                offer = self.drag(walls, "09 16")
                change()
                before = [self.times(task) for task in (roof, paint)]
                with self.assertRaisesRegex(UserError, "Somebody changed this"):
                    walls.pan_move_after(*offer["args"])
                self.assertEqual([self.times(task) for task in (roof, paint)], before)
                savepoint.rollback()
                self.env.invalidate_all()
        # What the screen makes up is not written either.
        offer = self.drag(walls, "09 16")
        offer["args"][0][0][3] = "2030-01-20 07:00:00"
        with self.assertRaisesRegex(UserError, "Somebody changed this"):
            walls.pan_move_after(*offer["args"])

    def test_a_new_line(self):
        """The one that waits moves, and not what else waits for the same."""
        walls = self.after("07 07", "09 16")
        other = self.after("08 07", "08 16", walls)
        roof = self.after("09 07", "09 16")
        paint = self.after("10 07", "10 16", roof)
        vals = {"depend_on_ids": [Command.link(walls.id)]}
        roof.pan_gantt_write(vals, {})
        offer = roof._pan_gantt_after(vals)
        self.assertEqual(roof.pan_move_after(*offer["args"]), [roof.id, paint.id])
        self.assertEqual(self.times(roof), ("10 07", "10 16"))
        self.assertEqual(self.times(paint), ("11 07", "11 16"))
        self.assertEqual(self.times(other), ("08 07", "08 16"))
        with self.assertRaisesRegex(ValidationError, "cannot depend on each other"):
            walls.pan_gantt_write({"depend_on_ids": [Command.link(paint.id)]}, {})

    def test_a_long_chain_is_quick(self):
        """No query per task to work it out."""
        chain = [self.after("07 07", "08 16")]
        for __ in range(3):
            chain.append(self.after("08 07", "08 16", chain[-1]))
        self.env.flush_all()
        self.env.invalidate_all()
        start = self.env.cr.sql_log_count
        self.assertEqual(len(chain[0]._pan_get_moves()[0]), 3)
        few = self.env.cr.sql_log_count - start
        for __ in range(12):
            chain.append(self.after("08 07", "08 16", chain[-1]))
        self.env.flush_all()
        self.env.invalidate_all()
        start = self.env.cr.sql_log_count
        self.assertEqual(len(chain[0]._pan_get_moves()[0]), 15)
        self.assertLessEqual(self.env.cr.sql_log_count - start, few + 2)
