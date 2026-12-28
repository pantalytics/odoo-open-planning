# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import json

from odoo.fields import Command
from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools import mute_logger

from .test_project_timeline import DATES, WEEK


@tagged("post_install", "-at_install")
class TestRpc(HttpCase):
    """What somebody gets done who leaves the screen alone and calls the server."""

    def setUp(self):
        super().setUp()
        company = self.env["res.company"].create({"name": "Other"})
        users = {
            "ann": {"groups": "project.group_project_user"},
            "eve": {"groups": "base.group_user"},
            "portal": {"groups": "base.group_portal"},
            "dirk": {
                "groups": "project.group_project_user",
                "company_id": company.id,
                "company_ids": [Command.set(company.ids)],
            },
        }
        self.users = {
            name: new_test_user(self.env, f"timeline_rpc_{name}", **values)
            for name, values in users.items()
        }
        projects = self.env["project.project"].create(
            [
                {
                    "name": "Everybody",
                    "privacy_visibility": "employees",
                    "company_id": self.env.company.id,
                },
                {"name": "Hidden", "privacy_visibility": "followers"},
            ]
        )
        self.shown, self.hidden = self.env["project.task"].create(
            [
                {
                    "name": project.name,
                    "project_id": project.id,
                    "user_ids": False,
                    "pan_planned_start": "2030-01-08 08:00:00",
                    "date_deadline": "2030-01-08 16:00:00",
                }
                for project in projects
            ]
        )
        self.env.flush_all()

    def call(self, login, method, *args):
        """The result, or the name of the error."""
        self.authenticate(f"timeline_rpc_{login}", f"timeline_rpc_{login}")
        params = {
            "model": "project.task",
            "method": method,
            "args": args,
            "kwargs": {},
        }
        with mute_logger(
            "odoo.http",
            "odoo.addons.base.models.ir_model",
            "odoo.addons.base.models.ir_rule",
        ):
            response = self.url_open(
                f"/web/dataset/call_kw/project.task/{method}",
                data=json.dumps({"jsonrpc": "2.0", "method": "call", "params": params}),
                headers={"Content-Type": "application/json"},
            ).json()
        if "error" in response:
            return response["error"]["data"]["name"].rsplit(".")[-1]
        return response["result"]

    def load(self, login, group="user_ids"):
        ids = (self.shown | self.hidden).ids
        result = self.call(
            login,
            "pan_gantt_load",
            [["id", "in", ids]],
            ["name"],
            *DATES,
            [group],
            WEEK,
        )
        return (
            result
            if isinstance(result, str)
            else [record["id"] for record in result["records"]]
        )

    def test_who_reads(self):
        self.assertEqual(self.load("ann"), self.shown.ids)
        self.assertEqual(self.load("dirk"), [])
        # As any list of tasks: Odoo lets employees read those of a project for all of them.
        self.assertEqual(self.load("eve"), self.shown.ids)
        self.assertIn(self.load("portal"), ("AccessError", []))

    def test_who_plans(self):
        vals = {"pan_planned_start": "2030-01-08 09:00:00"}
        for method, args in (
            ("pan_gantt_write", [{}]),
            ("pan_gantt_plan", list(DATES)),
        ):
            for login, task in (
                ("ann", self.hidden),
                ("dirk", self.shown),
                ("portal", self.shown),
                ("eve", self.shown),
            ):
                self.shown.date_deadline = self.hidden.date_deadline = (
                    "2030-01-08 16:00:00" if method == "pan_gantt_write" else False
                )
                self.env.flush_all()
                self.assertEqual(
                    self.call(login, method, task.ids, vals, *args),
                    "AccessError",
                    (login, method),
                )
                many = [[task.id, vals, {}]]
                self.assertEqual(
                    self.call(login, "pan_gantt_write_many", many), "AccessError", login
                )
        self.env.invalidate_all()
        self.assertEqual(str(self.shown.pan_planned_start), "2030-01-08 08:00:00")
        self.assertIs(
            self.call("ann", "pan_gantt_plan", self.shown.ids, vals, *DATES), True
        )
        self.env.invalidate_all()
        self.assertEqual(str(self.shown.pan_planned_start), "2030-01-08 09:00:00")

    def test_who_moves_along(self):
        for login, task in (
            ("ann", self.hidden),
            ("dirk", self.shown),
            ("portal", self.shown),
            ("eve", self.shown),
        ):
            self.assertEqual(
                self.call(login, "pan_move_after", task.ids, []), "AccessError", login
            )
        # Nothing was offered, so whatever is asked is not what the server makes of it.
        offered = [[self.shown.id, False, False, "2030-01-09 08:00:00", False]]
        self.assertEqual(
            self.call("ann", "pan_move_after", self.shown.ids, offered), "UserError"
        )
        for method in ("_pan_get_moves", "_pan_gantt_after"):
            self.assertEqual(self.call("ann", method, self.shown.ids), "AccessError")
