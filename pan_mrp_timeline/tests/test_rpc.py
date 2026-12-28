# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import json

from odoo.fields import Command
from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools import mute_logger

from .test_mrp_timeline import DATES, WEEK

MODEL = "mrp.production"


@tagged("post_install", "-at_install")
class TestRpc(HttpCase):
    """What somebody gets done who leaves the screen alone and calls the server."""

    def setUp(self):
        super().setUp()
        company = self.env["res.company"].create({"name": "Other"})
        other = {"company_id": company.id, "company_ids": [Command.set(company.ids)]}
        for name, groups, values in (
            ("maker", "mrp.group_mrp_user", {}),
            ("other", "mrp.group_mrp_user", other),
            ("employee", "base.group_user", {}),
            ("portal", "base.group_portal", {}),
        ):
            new_test_user(self.env, f"mrp_rpc_{name}", groups=groups, **values)
        product = self.env["product.product"].create({"name": "Table"})
        self.order = self.env[MODEL].create(
            {
                "product_id": product.id,
                "product_qty": 1,
                "date_start": "2030-01-08 08:00:00",
            }
        )
        self.env.flush_all()

    def call(self, login, method, *args):
        """The result, or the name of the error."""
        self.authenticate(f"mrp_rpc_{login}", f"mrp_rpc_{login}")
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

    def test_who_reads_and_moves(self):
        domain = [["id", "=", self.order.id]]
        vals = {"date_start": "2030-01-09 08:00:00"}
        for login, read in (
            ("other", []),
            ("employee", "AccessError"),
            ("portal", "AccessError"),
        ):
            result = self.call(
                login, "pan_gantt_load", domain, ["name"], *DATES, ["product_id"], WEEK
            )
            records = result if isinstance(result, str) else result["records"]
            if login == "portal" and records == []:
                # Subcontracting lets a portal user read the orders they make. This one makes none.
                self.assertIn("subcontractor_id", self.order._fields)
                read = []
            self.assertEqual(records, read, login)
            result = self.call(login, "pan_gantt_write", self.order.ids, vals, {})
            self.assertEqual(result, "AccessError", login)
        self.env.invalidate_all()
        self.assertEqual(str(self.order.date_start), "2030-01-08 08:00:00")
        self.assertIs(
            self.call("maker", "pan_gantt_write", self.order.ids, vals, {}), True
        )
        self.env.invalidate_all()
        self.assertEqual(str(self.order.date_start), "2030-01-09 08:00:00")
