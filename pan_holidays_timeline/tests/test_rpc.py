# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import json

from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools import mute_logger

from .test_holidays_timeline import DATES, MONTH, OFFICER

MODEL = "hr.leave.report.calendar"


@tagged("post_install", "-at_install")
class TestRpc(HttpCase):
    """What somebody gets to know who leaves the screen alone and calls the server."""

    def setUp(self):
        super().setUp()
        for name, groups in (("colleague", "base.group_user"), ("officer", OFFICER)):
            new_test_user(self.env, f"leave_rpc_{name}", groups=groups)
        self.employee = self.env["hr.employee"].create({"name": "Ann"})
        leave_type = self.env["hr.leave.type"].create(
            {"name": "Surgery", "requires_allocation": False}
        )
        self.env["hr.leave"].create(
            {
                "employee_id": self.employee.id,
                "holiday_status_id": leave_type.id,
                "request_date_from": "2030-01-08",
                "request_date_to": "2030-01-08",
            }
        )
        self.env.flush_all()

    def call(self, login, method, *args):
        """The result, or the name of the error."""
        self.authenticate(f"leave_rpc_{login}", f"leave_rpc_{login}")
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

    def load(self, login, domain=(), fields=("pan_reason",), group="employee_id"):
        domain = [["employee_id", "=", self.employee.id], *domain]
        result = self.call(
            login, "pan_gantt_load", domain, fields, *DATES, [group], MONTH
        )
        return result if isinstance(result, str) else result["records"]

    def test_the_reason_is_for_officers(self):
        self.assertEqual(self.load("officer")[0]["pan_reason"], "Surgery")
        self.assertEqual(self.load("colleague")[0]["pan_reason"], "Time Off")
        by_type = [["holiday_status_id.name", "=", "Surgery"]]
        self.assertTrue(self.load("officer", by_type))
        for asked in (
            {"domain": by_type},
            {"fields": ["holiday_status_id"]},
            {"group": "holiday_status_id"},
        ):
            self.assertEqual(self.load("colleague", **asked), "AccessError", asked)

    def test_nobody_changes_it_here(self):
        record = self.env[MODEL].search([("employee_id", "=", self.employee.id)])
        for login in ("colleague", "officer"):
            result = self.call(
                login,
                "pan_gantt_write",
                record.ids,
                {"start_datetime": "2030-01-09 08:00:00"},
                {},
            )
            self.assertEqual(result, "AccessError", login)
