# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import threading

from odoo import SUPERUSER_ID, api
from odoo.exceptions import UserError
from odoo.modules.registry import DummyRLock, Registry
from odoo.service.model import retrying
from odoo.tests import BaseCase, get_db_name, tagged
from odoo.tools import mute_logger


@tagged("post_install", "-at_install")
class TestConcurrent(BaseCase):
    """Two people at the same moment, each in a transaction of their own that is committed. What is made here is removed
    at the end."""

    def setUp(self):
        super().setUp()
        self.registry = Registry(get_db_name())
        # The tests run while the registry is locked by the thread that loads it; ours are other threads.
        lock = Registry._lock
        Registry._lock = DummyRLock()
        self.addCleanup(setattr, Registry, "_lock", lock)
        with self.registry.cursor() as cr:
            env = self.env_of(cr)
            project = env["project.project"].create(
                {"name": "Two at once", "allow_task_dependencies": True}
            )
            self.project_id = project.id
            first = second = env["project.task"]
            for day in ("08", "09"):
                second = env["project.task"].create(
                    {
                        "name": day,
                        "project_id": project.id,
                        "pan_planned_start": f"2030-01-{day} 08:00:00",
                        "date_deadline": f"2030-01-{day} 16:00:00",
                        "depend_on_ids": [(6, 0, first.ids)],
                    }
                )
                first = first or second
            self.first_id, self.second_id = first.id, second.id
            vals = {"date_deadline": "2030-01-09 16:00:00"}
            first.write(vals)
            self.args = first._pan_gantt_after(vals)["args"]
        self.addCleanup(self.clean)

    def env_of(self, cr):
        return api.Environment(cr, SUPERUSER_ID, {"tracking_disable": True})

    def clean(self):
        with self.registry.cursor() as cr:
            project = self.env_of(cr)["project.project"].browse(self.project_id)
            project.with_context(active_test=False).tasks.unlink()
            project.unlink()

    def together(self, *functions):
        """Every one has read the database before any of them writes, or the second would simply come after the first."""
        barrier = threading.Barrier(len(functions))
        results = [None] * len(functions)

        def run(index, function):
            with self.registry.cursor() as cr:
                env = self.env_of(cr)
                cr.execute("SELECT count(*) FROM project_task")
                barrier.wait(20)
                try:
                    results[index] = retrying(lambda: function(env), env)
                except UserError as error:
                    cr.rollback()
                    results[index] = str(error)

        threads = [
            threading.Thread(target=run, args=pair) for pair in enumerate(functions)
        ]
        with mute_logger("odoo.service.model", "odoo.sql_db"):
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(60)
        return results

    def move(self, env):
        return env["project.task"].browse(self.first_id).pan_move_after(*self.args)

    def test_two_people_move_the_same_along(self):
        results = self.together(self.move, self.move)
        self.assertIn([self.second_id], results)
        self.assertEqual(
            sum("Somebody changed this" in str(result) for result in results),
            1,
            results,
        )

    def test_somebody_drags_what_moves_along(self):
        """Whoever comes second is refused, and nothing is written over."""

        def drag(env):
            return (
                env["project.task"]
                .browse(self.second_id)
                .pan_gantt_write(
                    {"date_deadline": "2030-01-20 16:00:00"},
                    {"date_deadline": "2030-01-09 16:00:00"},
                )
            )

        results = self.together(self.move, drag)
        self.assertEqual(
            sum("Somebody changed this" in str(result) for result in results),
            1,
            results,
        )
