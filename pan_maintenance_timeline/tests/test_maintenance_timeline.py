# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from freezegun import freeze_time

from odoo.exceptions import UserError
from odoo.fields import Command, Datetime
from odoo.tests import TransactionCase, new_test_user, tagged

DATES = ("schedule_date", "schedule_end")
MANAGER = "maintenance.group_equipment_manager"
# Monday 7 to Sunday 13 January in Amsterdam.
WEEK = {
    "start": "2030-01-06 23:00:00",
    "stop": "2030-01-13 23:00:00",
    "first_day": "2030-01-07",
    "last_day": "2030-01-13",
    "scale": "week",
}


@tagged("post_install", "-at_install")
class TestMaintenanceTimeline(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        clock = freeze_time("2030-01-09 13:00:00")
        clock.start()
        cls.addClassCleanup(clock.stop)
        cls.company = cls.env["res.company"].create({"name": "Workshop"})
        cls.env.user.write({"company_ids": [Command.link(cls.company.id)]})
        cls.env = cls.env(
            context={
                **cls.env.context,
                "allowed_company_ids": cls.company.ids,
                "tracking_disable": True,
            }
        )
        cls.manager, cls.ann, cls.bob, cls.cas = (
            new_test_user(
                cls.env,
                f"maintenance_{name.lower()}",
                name=name,
                groups=groups,
                company_id=cls.company.id,
                company_ids=[Command.set(cls.company.ids)],
            )
            for name, groups in (
                ("Manager", MANAGER),
                ("Ann", "base.group_user"),
                ("Bob", "base.group_user"),
                ("Cas", "base.group_user"),
            )
        )
        cls.mechanics, cls.electric = cls.env["maintenance.team"].create(
            [
                {
                    "name": name,
                    "company_id": cls.company.id,
                    "member_ids": [Command.set(members.ids)],
                }
                for name, members in (
                    ("Mechanics", cls.ann | cls.bob),
                    ("Electric", cls.cas),
                )
            ]
        )
        cls.press = cls.env["maintenance.equipment"].create(
            {"name": "Press", "company_id": cls.company.id}
        )
        cls.request = cls.make("Oil", schedule_date="2030-01-10 08:00:00")
        cls.finished = cls.env["maintenance.stage"].search(
            [("done", "=", True)], limit=1
        )

    @classmethod
    def make(cls, name, **values):
        return cls.env["maintenance.request"].create(
            {
                "name": name,
                "company_id": cls.company.id,
                "maintenance_team_id": cls.mechanics.id,
                "equipment_id": cls.press.id,
                "user_id": cls.ann.id,
                **values,
            }
        )

    def load(self, domain=(), user=None, group="user_id", names=()):
        return (
            self.env["maintenance.request"]
            .with_user(user or self.manager)
            .pan_gantt_load(domain, [*DATES, *names], *DATES, [group], WEEK)
        )

    def drag(self, vals, request=None):
        request = request or self.request
        seen = {name: Datetime.to_string(request[name]) for name in DATES}
        request.with_user(self.manager).pan_gantt_write(vals, seen)

    def test_the_technicians_of_the_teams_have_a_row(self):
        def names(domain=(), user=None):
            rows = self.load(domain, user)["rows"]
            return rows and [row["name"] for row in rows]

        mine = [("maintenance_team_id", "in", (self.mechanics | self.electric).ids)]
        self.assertEqual(names(mine), ["Unassigned", "Ann", "Bob", "Cas"])
        self.assertEqual(
            names([("maintenance_team_id", "=", self.mechanics.id)]),
            ["Unassigned", "Ann", "Bob"],
        )
        self.assertEqual(
            names([("maintenance_team_id", "ilike", "electr")]), ["Unassigned", "Cas"]
        )
        self.assertEqual(names([("user_id", "=", self.bob.id)]), ["Unassigned", "Bob"])
        # A filter on requests does not hide anybody.
        self.assertEqual(
            names([*mine, ("stage_id.done", "=", True)]),
            ["Unassigned", "Ann", "Bob", "Cas"],
        )
        self.assertIsNone(names(user=self.ann))

    def test_another_company(self):
        other = self.env["res.company"].create({"name": "Elsewhere"})
        stranger = new_test_user(
            self.env,
            "maintenance_stranger",
            company_id=other.id,
            company_ids=[Command.set(other.ids)],
        )
        shared = self.env["maintenance.team"].create(
            {
                "name": "Shared",
                "company_id": False,
                "member_ids": [Command.set((stranger | self.cas).ids)],
            }
        )
        rows = self.load([("maintenance_team_id", "=", shared.id)])["rows"]
        self.assertEqual([row["name"] for row in rows], ["Unassigned", "Cas"])

    def test_per_team_and_equipment(self):
        for group in ("maintenance_team_id", "equipment_id"):
            result = self.load([("id", "=", self.request.id)], group=group)
            self.assertEqual(len(result["records"]), 1)
        arch = self.env["maintenance.request"].get_view(
            self.env.ref("maintenance.hr_equipment_request_view_search").id, "search"
        )["arch"]
        for group in ("maintenance_team_id", "equipment_id"):
            self.assertIn(f"{{'group_by': '{group}'}}", arch)

    def test_a_drag(self):
        self.drag(
            {
                "schedule_date": "2030-01-11 08:00:00",
                "schedule_end": "2030-01-11 11:00:00",
                "user_id": self.bob.id,
            }
        )
        self.assertEqual((self.request.duration, self.request.user_id), (3, self.bob))

    def test_done_and_cancelled_stay_where_they_are(self):
        vals = {
            "schedule_date": "2030-01-11 08:00:00",
            "schedule_end": "2030-01-11 09:00:00",
        }
        unplanned = self.make("Belt")
        for change in ({"stage_id": self.finished.id}, {"archive": True}):
            requests = self.make("Old", schedule_date="2030-01-10 08:00:00"), unplanned
            for request in requests:
                request.write(change)
            with self.assertRaises(UserError):
                self.drag(vals, requests[0])
            with self.assertRaises(UserError):
                unplanned.with_user(self.manager).pan_gantt_plan(vals, *DATES)
            unplanned.write({"archive": False, "stage_id": self.request.stage_id.id})
        unplanned.with_user(self.manager).pan_gantt_plan(vals, *DATES)
        self.assertEqual(
            Datetime.to_string(unplanned.schedule_date), "2030-01-11 08:00:00"
        )

    def test_late(self):
        late = self.make("Leak", schedule_date="2030-01-08 08:00:00")
        self.assertTrue(late.pan_is_late)
        self.assertFalse(self.request.pan_is_late)
        self.assertFalse(self.make("Belt").pan_is_late)
        late.stage_id = self.finished
        self.assertFalse(late.pan_is_late)

    def test_in_the_view_switcher(self):
        view = self.env.ref("maintenance.hr_equipment_request_view_kanban")
        calendar = self.env.ref("maintenance.hr_equipment_view_calendar")
        modes = ["kanban", "list", "form", "pivot", "graph", "calendar", "pan_gantt"]
        for name, first, views in (
            ("hr_equipment_request_action", view, [*modes, "activity"]),
            ("hr_equipment_todo_request_action_from_dashboard", None, None),
            ("hr_equipment_request_action_from_equipment", None, None),
            ("hr_equipment_request_action_cal", calendar, None),
        ):
            action = self.env.ref(f"maintenance.{name}")
            shown = [mode for __, mode in action.views]
            self.assertEqual(shown.count("pan_gantt"), 1, name)
            self.assertEqual(shown[0], action.view_mode.split(",")[0], name)
            self.assertEqual(
                set(shown), {*action.view_mode.split(","), "pan_gantt"}, name
            )
            self.assertNotIn("pan_gantt", action.view_mode)
            if first:
                self.assertEqual(action.views[0][0], first.id, name)
            if views:
                self.assertEqual(shown, views)
