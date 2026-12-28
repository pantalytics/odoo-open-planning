# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import json

from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools import mute_logger

from .test_event_track_timeline import DATES, DAY

MODEL = "event.track"


@tagged("post_install", "-at_install")
class TestRpc(HttpCase):
    """What somebody gets to know who leaves the screen alone and calls the server."""

    def setUp(self):
        super().setUp()
        for name, groups in (
            ("colleague", "base.group_user"),
            ("portal", "base.group_portal"),
        ):
            new_test_user(self.env, f"track_rpc_{name}", groups=groups)
        event = self.env["event.event"].create(
            {
                "name": "Fair",
                "date_begin": "2030-01-08 07:00:00",
                "date_end": "2030-01-09 17:00:00",
                "is_published": True,
            }
        )
        self.track = self.env[MODEL].create(
            {
                "name": "Secret Guest",
                "event_id": event.id,
                "date": "2030-01-08 09:00:00",
                "is_published": False,
            }
        )
        self.env.flush_all()

    def call(self, login, method, *args):
        """The result, or the name of the error."""
        self.authenticate(f"track_rpc_{login}", f"track_rpc_{login}")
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

    def test_a_visitor_does_not_see_what_is_not_published(self):
        domain = [["id", "=", self.track.id]]
        for login, count in (("colleague", 1), ("portal", 0)):
            for group in ("location_id", "stage_id"):
                result = self.call(
                    login, "pan_gantt_load", domain, ["name"], *DATES, [group], DAY
                )
                self.assertIsInstance(result, dict, (login, group, result))
                self.assertEqual(len(result["records"]), count, login)

    def test_only_event_users_change_it(self):
        for login in ("colleague", "portal"):
            result = self.call(
                login,
                "pan_gantt_write",
                self.track.ids,
                {"date": "2030-01-08 10:00:00"},
                {},
            )
            self.assertEqual(result, "AccessError", login)
