# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import json
from datetime import timedelta
from urllib.parse import quote

from odoo import fields
from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools import mute_logger


@tagged("post_install", "-at_install")
class TestRpc(HttpCase):
    """What somebody gets done who leaves the screen alone and calls the server."""

    def setUp(self):
        super().setUp()
        self.users = {
            "ann": new_test_user(self.env, "rpc_ann", groups="base.group_user"),
            "bob": new_test_user(self.env, "rpc_bob", groups="base.group_user"),
            "portal": new_test_user(self.env, "rpc_portal", groups="base.group_portal"),
        }
        self.people = {
            name: self.env["hr.employee"]
            .create({"name": name, "user_id": self.users[name].id})
            .resource_id
            for name in ("ann", "bob")
        }
        start = fields.Datetime.now() + timedelta(days=7)
        times = {
            "start": start,
            "stop": start + timedelta(hours=8),
            "planner_note": "Secret",
        }
        self.mine, self.bobs, self.free, self.draft = self.env[
            "pan.planning.shift"
        ].create(
            [
                {**times, "resource_id": self.people["ann"].id},
                {**times, "resource_id": self.people["bob"].id},
                {
                    **times,
                    "resource_id": False,
                    "start": start + timedelta(days=1),
                    "stop": start + timedelta(days=2),
                },
                {**times, "resource_id": self.people["ann"].id},
            ]
        )
        (self.mine | self.bobs | self.free)._publish()
        self.env.flush_all()

    def call(self, login, model, method, *args, **kwargs):
        """The result, or the name of the error."""
        self.authenticate(f"rpc_{login}", f"rpc_{login}")
        params = {"model": model, "method": method, "args": args, "kwargs": kwargs}
        with mute_logger(
            "odoo.http",
            "odoo.addons.base.models.ir_model",
            "odoo.addons.base.models.ir_rule",
        ):
            response = self.url_open(
                f"/web/dataset/call_kw/{model}/{method}",
                data=json.dumps({"jsonrpc": "2.0", "method": "call", "params": params}),
                headers={"Content-Type": "application/json"},
            ).json()
        return (
            response["error"]["data"]["name"].rsplit(".")[-1]
            if "error" in response
            else response["result"]
        )

    def shift(self, login, method, *args, **kwargs):
        return self.call(login, "pan.planning.shift", method, *args, **kwargs)

    def seen(self, login, method, shift=None, *args, **kwargs):
        """The same on the schedule, for employees."""
        ids = [[shift.id * 2]] if shift else []
        return self.call(login, "pan.planning.schedule", method, *ids, *args, **kwargs)

    def test_nobody_writes(self):
        values = {
            "resource_id": self.people["ann"].id,
            "start": "2030-01-07 08:00:00",
            "stop": "2030-01-07 09:00:00",
        }
        for login in ("ann", "portal"):
            self.assertEqual(self.shift(login, "create", [values]), "AccessError")
            for shift in (self.mine, self.bobs, self.free):
                self.assertEqual(
                    self.shift(login, "write", shift.ids, {"note": "Hi"}), "AccessError"
                )
                self.assertEqual(self.shift(login, "unlink", shift.ids), "AccessError")
                self.assertEqual(self.shift(login, "copy", shift.ids), "AccessError")
                self.assertEqual(
                    self.shift(login, "action_reset_to_draft", shift.ids), "AccessError"
                )
                self.assertEqual(
                    self.seen(login, "write", shift, {"note": "Hi"}), "AccessError"
                )
                self.assertEqual(self.seen(login, "unlink", shift), "AccessError")
            self.assertEqual(self.seen(login, "create", None, [values]), "AccessError")
            self.assertEqual(
                self.call(login, "resource.resource", "action_pan_new_employee"),
                "AccessError",
            )
            context = {"pan_gantt_scale": "week", "pan_gantt_first_day": "2030-01-07"}
            self.assertEqual(
                self.shift(login, "action_copy_previous_week", [], context=context),
                "AccessError",
            )
            for method, args in (
                ("action_publish", [self.mine.ids]),
                ("action_create_days", [{}, ["2030-01-07"]]),
                ("action_fill_rows", [{}, [[{}, ["2030-01-07"]]]]),
                ("action_print_week", [[]]),
                (
                    "pan_gantt_write_many",
                    [[[self.mine.id, {"start": "2030-01-07 07:00:00"}, {}]]],
                ),
                (
                    "pan_gantt_split",
                    [
                        self.mine.ids,
                        {"stop": "2030-01-07 10:00:00"},
                        {"start": "2030-01-07 10:00:00"},
                        {},
                    ],
                ),
            ):
                self.assertEqual(self.shift(login, method, *args), "AccessError")
            self.assertEqual(
                self.call(login, "pan.planning.template", "search_read", [], ["name"]),
                "AccessError",
            )
            period = {
                "pan_gantt_start": "2000-01-01 00:00:00",
                "pan_gantt_stop": "2100-01-01 00:00:00",
            }
            for ids, context in ((self.free.ids, {}), ([], period)):
                self.assertEqual(
                    self.shift(login, "action_auto_plan", ids, context=context),
                    "AccessError",
                )
            undo = [{"id": self.free.id, "seen": "", "made": True}]
            self.assertEqual(
                self.shift(login, "action_undo_auto_plan", undo), "AccessError"
            )

    def test_what_starts_with_an_underscore_is_not_there(self):
        for method in (
            "_publish",
            "_write_shifts",
            "_claim",
            "_copy_week",
            "_mail_taken",
            "_start_repeat",
            "_auto_plan",
            "_auto_plan_period",
        ):
            self.assertEqual(self.shift("ann", method, self.mine.ids), "AccessError")
        self.assertEqual(
            self.seen("ann", "_claim_mine", self.mine, "is_mine", ""), "AccessError"
        )

    def test_the_print_of_a_week_is_for_planners(self):
        options = json.dumps(
            {
                "first_day": "2030-01-07",
                "start": "2030-01-06 23:00:00",
                "stop": "2030-01-13 23:00:00",
            }
        )
        url = f"/report/html/pan_planning.report_week?options={quote(options)}"
        planner = new_test_user(
            self.env, "rpc_planner", groups="pan_planning.group_planner"
        )
        for login, status in (("ann", 403), ("portal", 403), (planner.login[4:], 200)):
            self.authenticate(f"rpc_{login}", f"rpc_{login}")
            with mute_logger("odoo.http"):
                self.assertEqual(self.url_open(url).status_code, status, login)

    def test_reads_only_what_is_theirs(self):
        self.assertEqual(
            {row["id"] for row in self.seen("ann", "search_read", None, [], ["id"])},
            {self.mine.id * 2, self.free.id * 2},
        )
        self.assertEqual(self.seen("ann", "read", self.bobs, ["start"]), "AccessError")
        self.assertEqual(self.seen("ann", "read", self.draft, ["start"]), [])
        for name in ("shift_id", "planner_note"):
            self.assertNotIn(name, self.seen("ann", "read", self.mine)[0])
        for method, args in (
            ("read", [["shift_id"]]),
            ("search_count", [[("shift_id.planner_note", "=", "Secret")]]),
            ("search", [[], 0, 1, "shift_id"]),
        ):
            shift = self.mine if method == "read" else None
            self.assertEqual(self.seen("ann", method, shift, *args), "AccessError")
        self.assertEqual(
            self.seen("portal", "search_read", None, [], ["id"]), "AccessError"
        )
        for model in (
            "shift",
            "repeat",
            "sending",
            "sending.line",
            "cancelled",
            "link",
            "publish",
            "hours.report",
        ):
            for login in ("ann", "portal"):
                self.assertEqual(
                    self.call(
                        login, f"pan.planning.{model}", "search_read", [], ["id"]
                    ),
                    "AccessError",
                )

    def test_the_timeline_tells_no_more(self):
        period = {
            "start": "2000-01-01 00:00:00",
            "stop": "2100-01-01 00:00:00",
            "first_day": "",
            "last_day": "",
        }
        args = ([], ["resource_id"], "start", "stop", ["resource_id"], period)
        result = self.seen("ann", "pan_gantt_load", None, *args)
        self.assertEqual(
            {record["id"] for record in result["records"]},
            {self.mine.id * 2, self.free.id * 2},
        )
        self.assertIsNone(result["rows"])
        for login in ("ann", "portal"):
            self.assertEqual(self.shift(login, "pan_gantt_load", *args), "AccessError")
        self.assertEqual(
            self.seen("portal", "pan_gantt_load", None, *args), "AccessError"
        )
        hidden = ([], ["shift_id"], *args[2:])
        self.assertEqual(
            self.seen("ann", "pan_gantt_load", None, *hidden), "AccessError"
        )

    def test_a_change_is_not_there_before_it_is_published(self):
        self.mine.write({"note": "Not yet", "resource_id": self.people["bob"].id})
        self.free.unlink()
        self.env.flush_all()
        fields_ = ["note", "resource_id"]
        rows = self.seen("ann", "search_read", None, [], fields_)
        self.assertEqual(
            [
                (row["note"], row["resource_id"] and row["resource_id"][1])
                for row in rows
            ],
            [(False, "ann")],
        )
        rows = self.seen("bob", "search_read", None, [], ["id"])
        self.assertEqual([row["id"] for row in rows], [self.bobs.id * 2])

    def test_acts_only_for_themselves(self):
        self.env.company.pan_planning_change = "swap"
        self.assertEqual(self.seen("ann", "action_ask_swap", self.bobs), "AccessError")
        self.assertEqual(self.seen("ann", "action_take", self.bobs), "AccessError")
        for name in (
            "action_take",
            "action_ask_swap",
            "action_keep",
            "action_give_back",
        ):
            self.assertEqual(self.seen("portal", name, self.free), "AccessError")
        for name in ("_take", "_ask_swap", "_keep", "_give_back"):
            self.assertEqual(
                self.seen("ann", name, self.bobs, self.people["bob"].id), "AccessError"
            )
        done = self.seen("ann", "action_take", self.free)
        self.assertEqual(done["params"]["title"], "This shift is yours now.")
        self.assertEqual(self.free.resource_id, self.people["ann"])
        self.assertEqual(
            self.seen("ann", "action_take", self.free), "UserError", "a second click"
        )
        done = self.seen("ann", "action_ask_swap", self.mine)
        self.assertEqual(done["tag"], "pan_planning.shift_done")
        self.assertEqual(self.seen("bob", "action_ask_swap", self.mine), "UserError")
        self.assertEqual(self.seen("bob", "action_keep", self.mine), "UserError")
        self.assertEqual(self.mine.resource_id, self.people["ann"])

    def test_the_calendar_address_is_only_ones_own(self):
        feed = "pan.planning.feed"
        self.env.company.pan_planning_feed = False
        self.assertEqual(
            self.seen("ann", "action_add_to_calendar", None, []), "UserError"
        )
        self.env.company.pan_planning_feed = True
        self.assertEqual(
            self.seen("portal", "action_add_to_calendar", None, []), "AccessError"
        )
        mine = self.seen("ann", "action_add_to_calendar", None, [])["res_id"]
        self.assertTrue(self.call("ann", feed, "read", [mine], ["url"])[0]["url"])
        self.assertEqual(self.call("bob", feed, "search_read", [], ["url"]), [])
        for login in ("bob", "portal"):
            for name in (
                "action_google",
                "action_other_app",
                "action_renew",
                "action_withdraw",
            ):
                self.assertEqual(
                    self.call(login, feed, name, [mine]), "AccessError", name
                )
        values = {"resource_id": self.people["bob"].id}
        self.assertEqual(self.call("ann", feed, "create", [values]), "AccessError")
        self.assertEqual(self.call("ann", feed, "unlink", [mine]), "AccessError")
        for name in ("_get_or_make", "_get_by_token", "_get_calendar"):
            self.assertEqual(self.call("ann", feed, name, [mine]), "AccessError")
        self.assertTrue(self.call("ann", feed, "action_renew", [mine])["res_id"])
