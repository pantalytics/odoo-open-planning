# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import json

from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools import mute_logger

from .test_attendance_timeline import DATES, OFFICER, WEEK

MODEL = "hr.attendance"


@tagged("post_install", "-at_install")
class TestRpc(HttpCase):
    """What somebody gets to know who leaves the screen alone and calls the server."""

    def setUp(self):
        super().setUp()
        self.users = {
            name: new_test_user(self.env, f"attendance_rpc_{name}", groups=groups)
            for name, groups in (
                ("ann", "base.group_user"),
                ("colleague", "base.group_user"),
                ("officer", OFFICER),
            )
        }
        self.employee = self.env["hr.employee"].create(
            {"name": "Ann", "user_id": self.users["ann"].id}
        )
        self.attendance = self.env[MODEL].create(
            {
                "employee_id": self.employee.id,
                "check_in": "2030-01-08 08:00:00",
                "check_out": "2030-01-08 16:00:00",
            }
        )
        self.env.flush_all()

    def call(self, login, method, *args):
        """The result, or the name of the error."""
        self.authenticate(f"attendance_rpc_{login}", f"attendance_rpc_{login}")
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

    def test_who_sees_it(self):
        domain = [["employee_id", "=", self.employee.id]]
        for login, count in (("ann", 1), ("colleague", 0), ("officer", 0)):
            result = self.call(
                login, "pan_gantt_load", domain, DATES, *DATES, ["employee_id"], WEEK
            )
            self.assertEqual(len(result["records"]), count, login)
            self.assertFalse(result["rows"], login)
            self.assertEqual(len(result["info"]), count, login)

    def test_nobody_changes_what_is_not_theirs_to_change(self):
        for login in self.users:
            for vals in (
                {"pan_stop": "2030-01-08 20:00:00"},
                {"check_out": "2030-01-08 20:00:00"},
            ):
                result = self.call(
                    login, "pan_gantt_write", self.attendance.ids, vals, {}
                )
                self.assertEqual(result, "AccessError", login)
                many = [[self.attendance.id, vals, {}]]
                result = self.call(login, "pan_gantt_write_many", many)
                self.assertEqual(result, "AccessError", login)

    def test_the_end_is_not_written_past_the_checks(self):
        self.employee.attendance_manager_id = self.users["officer"]
        self.env.flush_all()
        self.call(
            "officer",
            "write",
            self.attendance.ids,
            {"pan_stop": "2030-01-08 20:00:00"},
        )
        self.env.invalidate_all()
        self.assertEqual(str(self.attendance.check_out), "2030-01-08 16:00:00")
