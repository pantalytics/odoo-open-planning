# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import json

from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools import mute_logger

from .test_maintenance_timeline import DATES, WEEK

MODEL = "maintenance.request"


@tagged("post_install", "-at_install")
class TestRpc(HttpCase):
    """What somebody gets to know who leaves the screen alone and calls the server."""

    def setUp(self):
        super().setUp()
        users = [
            new_test_user(self.env, f"maintenance_rpc_{name}", groups="base.group_user")
            for name in ("ann", "colleague")
        ]
        team = self.env["maintenance.team"].create(
            {"name": "Mechanics", "member_ids": [user.id for user in users]}
        )
        self.request = self.env[MODEL].create(
            {
                "name": "Oil",
                "maintenance_team_id": team.id,
                "user_id": users[0].id,
                "schedule_date": "2030-01-08 08:00:00",
            }
        )
        self.env.flush_all()

    def call(self, login, method, *args):
        """The result, or the name of the error."""
        self.authenticate(f"maintenance_rpc_{login}", f"maintenance_rpc_{login}")
        params = {"model": MODEL, "method": method, "args": args, "kwargs": {}}
        with mute_logger(
            "odoo.http",
            "odoo.models",
            "odoo.addons.base.models.ir_model",
            "odoo.addons.base.models.ir_rule",
        ):
            response = self.url_open(
                f"/web/dataset/call_kw/{MODEL}/{method}",
                data=json.dumps({"jsonrpc": "2.0", "method": "call", "params": params}),
                headers={"Content-Type": "application/json"},
            ).json()
        if "error" in response:
            return response["error"]["data"]["name"].rsplit(".")[-1]
        return response["result"]

    def test_a_user_sees_and_changes_their_own_requests_only(self):
        for login, count in (("ann", 1), ("colleague", 0)):
            result = self.call(
                login,
                "pan_gantt_load",
                [["id", "=", self.request.id]],
                ["name"],
                *DATES,
                ["user_id"],
                WEEK,
            )
            self.assertEqual(len(result["records"]), count, login)
            self.assertIsNone(result["rows"], login)
            self.assertEqual(len(result["info"]), count, login)
        for method in ("pan_gantt_write", "pan_gantt_plan"):
            args = [{}] if method == "pan_gantt_write" else DATES
            result = self.call(
                "colleague",
                method,
                self.request.ids,
                {"schedule_date": "2030-01-09 08:00:00"},
                *args,
            )
            self.assertEqual(result, "AccessError", method)
