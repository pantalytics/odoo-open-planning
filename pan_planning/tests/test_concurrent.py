# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import threading
import uuid
from datetime import timedelta

from odoo import SUPERUSER_ID, api, fields
from odoo.modules.registry import DummyRLock, Registry
from odoo.service.model import retrying
from odoo.sql_db import db_connect
from odoo.tests import BaseCase, get_db_name, tagged
from odoo.tools import mute_logger

from ..tools import week_start


class ConcurrentCase(BaseCase):
    """Two people, two tabs or two jobs at the same moment, each in a transaction of its own that is committed, as
    a test in one transaction proves nothing about that. What is made here is removed at the end."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dbname = get_db_name()
        cls.registry = Registry(cls.dbname)
        # The tests run while the registry is locked by the thread that loads it; ours are other threads.
        lock = Registry._lock
        Registry._lock = DummyRLock()
        cls.addClassCleanup(setattr, Registry, "_lock", lock)

    def setUp(self):
        super().setUp()
        self.name = f"concurrent {uuid.uuid4()}"
        self.addCleanup(self.clean)
        monday = week_start(fields.Date.today()) + timedelta(days=14)
        self.monday = fields.Datetime.to_datetime(monday)
        with self.transaction() as env:
            company = env["res.company"].create(
                {"name": self.name, "pan_planning_months_ahead": 1}
            )
            env.user.company_ids |= company
            self.company_id = company.id
            users = env["res.users"].create(
                [
                    {
                        "name": f"{self.name} {n}",
                        "login": f"{self.name} {n}",
                        "company_id": company.id,
                        "company_ids": [(6, 0, company.ids)],
                        "group_ids": [(6, 0, env.ref("base.group_user").ids)],
                    }
                    for n in range(2)
                ]
            )
            self.user_ids = users.ids
            people = env["hr.employee"].create(
                [
                    {
                        "name": user.name,
                        "user_id": user.id,
                        "company_id": company.id,
                        "work_email": "x@example.com",
                    }
                    for user in users
                ]
            )
            self.resource_ids = people.resource_id.ids

    def transaction(self, uid=SUPERUSER_ID):
        return _Transaction(
            self.registry, self.dbname, uid, getattr(self, "company_id", None)
        )

    def clean(self):
        with self.transaction() as env:
            company = env["res.company"].browse(self.company_id)
            env["mail.mail"].search([("email_to", "=", "x@example.com")]).unlink()
            for model in ("shift", "repeat", "sending", "cancelled"):
                env[f"pan.planning.{model}"].search(
                    [("company_id", "=", company.id)]
                ).with_context(repeat_scope=False).unlink()
            env["pan.planning.cancelled"].search(
                [("company_id", "=", company.id)]
            ).unlink()
            employees = (
                env["hr.employee"]
                .with_context(active_test=False)
                .search([("company_id", "=", company.id)])
            )
            resources = employees.resource_id
            employees.unlink()
            resources.exists().unlink()
            users = env["res.users"].browse(self.user_ids)
            partners = users.partner_id
            users.unlink()
            partners.unlink()
            company.active = False
            company.name = f"{self.name} (test, archived)"

    def together(self, *functions):
        """Run each in its own thread and transaction, all at the same moment, with the retries a request gets.

        Every one has read the database before any of them writes, or the second would simply come after the first.
        """
        barrier = threading.Barrier(len(functions))
        results = [None] * len(functions)

        def run(index, uid, function):
            with self.transaction(uid) as env:
                env.cr.execute("SELECT count(*) FROM pan_planning_shift")
                barrier.wait(20)
                try:
                    results[index] = retrying(lambda: function(env), env)
                except Exception as error:  # noqa: BLE001 - the test looks at it
                    env.cr.rollback()
                    results[index] = error

        threads = [
            threading.Thread(target=run, args=(n, *function))
            for n, function in enumerate(functions)
        ]
        with mute_logger("odoo.service.model", "odoo.sql_db"):
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(60)
        return results

    def went_well(self, results):
        return sum(not isinstance(result, Exception) for result in results)

    def make_shifts(self, count=1, **values):
        with self.transaction() as env:
            return (
                env["pan.planning.shift"]
                .create(
                    [
                        {
                            "company_id": self.company_id,
                            "resource_id": self.resource_ids[0],
                            "start": self.monday + timedelta(days=n, hours=8),
                            "stop": self.monday + timedelta(days=n, hours=16),
                            **values,
                        }
                        for n in range(count)
                    ]
                )
                .ids
            )

    def give_role(self, people):
        """The first ``people`` can be planned by Auto Plan."""
        with self.transaction() as env:
            role = env["pan.planning.role"].create({"name": self.name})
            resources = env["resource.resource"].browse(self.resource_ids[:people])
            resources.pan_role_ids = role
            self.addCleanup(self.remove, role)
            return role.id

    def remove(self, records):
        with self.transaction() as env:
            records.with_env(env).unlink()


@tagged("post_install", "-at_install")
class TestConcurrent(ConcurrentCase):
    def test_copy_week_from_two_tabs(self):
        self.make_shifts(5)
        target = (self.monday + timedelta(days=7)).date()

        def copy(env):
            return len(
                env["pan.planning.shift"]._copy_week(
                    target, [("company_id", "=", self.company_id)]
                )
            )

        results = self.together((SUPERUSER_ID, copy), (SUPERUSER_ID, copy))
        self.assertEqual(sorted(results), [0, 5])

    def test_publish_from_two_tabs(self):
        ids = self.make_shifts(3)

        def publish(env):
            return len(env["pan.planning.shift"].browse(ids)._publish())

        results = self.together((SUPERUSER_ID, publish), (SUPERUSER_ID, publish))
        self.assertEqual(sorted(results), [0, 1])
        with self.transaction() as env:
            self.assertEqual(
                env["mail.mail"].search_count([("email_to", "=", "x@example.com")]), 1
            )

    def test_two_planners_drag_one_shift(self):
        """Each saw it on Monday: one of them moves it, the other hears that it is not there any more."""
        ids = self.make_shifts()
        seen = {
            "start": fields.Datetime.to_string(self.monday + timedelta(hours=8)),
            "stop": fields.Datetime.to_string(self.monday + timedelta(hours=16)),
            "resource_id": self.resource_ids[0],
        }

        def drag(days):
            values = {
                "start": self.monday + timedelta(days=days, hours=8),
                "stop": self.monday + timedelta(days=days, hours=16),
            }
            return lambda env: (
                env["pan.planning.shift"].browse(ids).pan_gantt_write(values, seen)
            )

        results = self.together((SUPERUSER_ID, drag(1)), (SUPERUSER_ID, drag(2)))
        self.assertEqual(sum(result is True for result in results), 1, results)
        self.assertEqual(
            sum("Somebody changed this" in str(result) for result in results),
            1,
            results,
        )

    def test_two_people_take_one_shift(self):
        ids = self.make_shifts(resource_id=False, state="published")

        def take(env):
            return env["pan.planning.schedule"].browse(ids[0] * 2).action_take()

        results = self.together(*((uid, take) for uid in self.user_ids))
        self.assertEqual(self.went_well(results), 1, results)
        self.assertEqual(
            sum("not free any more" in str(result) for result in results), 1, results
        )

    def test_one_takes_two_shifts_of_the_same_time(self):
        first, second = (
            self.make_shifts(resource_id=False, state="published") for __ in range(2)
        )
        takes = [
            lambda env, ids=ids: (
                env["pan.planning.schedule"].browse(ids[0] * 2).action_take()
            )
            for ids in (first, second)
        ]
        results = self.together(*((self.user_ids[0], take) for take in takes))
        self.assertEqual(self.went_well(results), 1, results)

    def test_auto_plan_from_two_tabs(self):
        role_id = self.give_role(2)
        ids = self.make_shifts(5, resource_id=False, role_id=role_id)

        def auto_plan(env):
            return len(env["pan.planning.shift"].browse(ids)._auto_plan()["given"])

        results = self.together((SUPERUSER_ID, auto_plan), (SUPERUSER_ID, auto_plan))
        self.assertEqual(sorted(results), [0, 5])

    def test_auto_plan_of_two_planners_books_nobody_twice(self):
        """Other shifts at the same time, and one person for them."""
        role_id = self.give_role(1)
        first, second = (
            self.make_shifts(resource_id=False, role_id=role_id) for __ in range(2)
        )

        def auto_plan(ids):
            return lambda env: len(
                env["pan.planning.shift"].browse(ids)._auto_plan()["given"]
            )

        results = self.together(
            (SUPERUSER_ID, auto_plan(first)), (SUPERUSER_ID, auto_plan(second))
        )
        self.assertEqual(sorted(results), [0, 1])

    def test_auto_plan_while_somebody_takes_the_shift(self):
        """Whoever is first has it, and it is never taken away again."""
        role_id = self.give_role(1)
        ids = self.make_shifts(resource_id=False, role_id=role_id, state="published")

        def take(env):
            return env["pan.planning.schedule"].browse(ids[0] * 2).action_take()

        def auto_plan(env):
            return len(env["pan.planning.shift"].browse(ids)._auto_plan()["given"])

        # The second user has no role, which may take everything, and is not one Auto Plan would choose.
        taken, planned = self.together(
            (self.user_ids[1], take), (SUPERUSER_ID, auto_plan)
        )
        with self.transaction() as env:
            resource = env["pan.planning.shift"].browse(ids).resource_id
        if planned:
            self.assertIn("not free any more", str(taken))
            self.assertEqual(resource.id, self.resource_ids[0])
        else:
            self.assertNotIsInstance(taken, Exception)
            self.assertEqual(resource.id, self.resource_ids[1])

    def test_auto_plan_while_somebody_takes_another_shift(self):
        """Of the same time, for the only person there is."""
        role_id = self.give_role(1)
        values = {"resource_id": False, "role_id": role_id, "state": "published"}
        first, second = (self.make_shifts(**values) for __ in range(2))

        def take(env):
            return env["pan.planning.schedule"].browse(first[0] * 2).action_take()

        def auto_plan(env):
            return len(env["pan.planning.shift"].browse(second)._auto_plan()["given"])

        self.together((self.user_ids[0], take), (SUPERUSER_ID, auto_plan))
        with self.transaction() as env:
            shifts = env["pan.planning.shift"].browse(first + second)
            self.assertEqual(len(shifts.filtered("resource_id")), 1)

    def test_with_a_link_and_with_a_login(self):
        """One person by their link, the other by their login: the shift goes to one of them."""
        with self.transaction() as env:
            env["res.company"].browse(self.company_id).write(
                {"pan_planning_links": True, "pan_planning_link_act": True}
            )
            values = {"resource_id": self.resource_ids[0]}
            link_id = env["pan.planning.link"].create(values).id
            nobody = env.ref("base.public_user").id
        ids = self.make_shifts(resource_id=False, state="published")
        other = self.make_shifts(resource_id=False, state="published")

        def by_link(row):
            return lambda env: (
                env["pan.planning.link"].sudo().browse(link_id)._act("take", str(row))
            )

        def by_login(row):
            return lambda env: env["pan.planning.schedule"].browse(row).action_take()

        results = self.together(
            (nobody, by_link(ids[0] * 2)), (self.user_ids[1], by_login(ids[0] * 2))
        )
        self.assertEqual(self.went_well(results), 1, results)
        self.assertEqual(
            sum("not free any more" in str(result) for result in results), 1, results
        )
        with self.transaction() as env:
            env["pan.planning.shift"].browse(ids).unlink()
        more = self.make_shifts(resource_id=False, state="published")
        results = self.together(
            *((nobody, by_link(row * 2)) for row in (*other, *more))
        )
        self.assertEqual(self.went_well(results), 1, results)

    def test_two_taps_on_add_to_my_calendar(self):
        with self.transaction() as env:
            env["res.company"].browse(self.company_id).pan_planning_feed = True

        def add(env):
            return env["pan.planning.schedule"].action_add_to_calendar()["res_id"]

        first, second = self.together(*((self.user_ids[0], add) for __ in range(2)))
        self.assertIsInstance(first, int)
        self.assertEqual(first, second)

    def test_two_runs_of_the_job(self):
        self.make_shifts(is_repeated=True, repeat_unit="day")
        with self.transaction() as env:
            env["res.company"].browse(self.company_id).pan_planning_months_ahead = 6
            before = env["pan.planning.shift"].search_count(
                [("company_id", "=", self.company_id)]
            )

        def job(env):
            env["pan.planning.repeat"]._cron_generate()

        self.assertEqual(
            self.together((SUPERUSER_ID, job), (SUPERUSER_ID, job)), [None, None]
        )
        with self.transaction() as env:
            repeat = env["pan.planning.repeat"].search(
                [("company_id", "=", self.company_id)]
            )
            shifts = env["pan.planning.shift"].search([("repeat_id", "=", repeat.id)])
            self.assertGreater(len(shifts), before)
            self.assertEqual(
                sorted(shifts.mapped("repeat_index")),
                list(range(repeat.last_index + 1)),
            )
            self.assertEqual(len(set(shifts.mapped("start"))), len(shifts))


class _Transaction:
    """An environment on a real cursor: committed at the end, rolled back on an error."""

    def __init__(self, registry, dbname, uid, company_id):
        self.registry, self.dbname, self.uid, self.company_id = (
            registry,
            dbname,
            uid,
            company_id,
        )

    def __enter__(self):
        self.cr = db_connect(self.dbname).cursor()
        self.cr.transaction = None
        context = {"allowed_company_ids": [self.company_id]} if self.company_id else {}
        return api.Environment(self.cr, self.uid, context)

    def __exit__(self, error_type, error, traceback):
        try:
            if error_type is None:
                self.cr.commit()
            else:
                self.cr.rollback()
        finally:
            self.cr.close()
