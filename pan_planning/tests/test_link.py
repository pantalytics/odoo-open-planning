# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import HttpCase, tagged

from .common import PlanningCase


@tagged("post_install", "-at_install")
class TestLinkRules(PlanningCase):
    def test_off_by_default(self):
        Link = self.env["pan.planning.link"].with_user(self.planner)
        with self.assertRaises(UserError):
            Link.create({"resource_id": self.ann.id, "company_id": self.company.id})
        self.company.pan_planning_links = True
        link = Link.create(
            {"resource_id": self.ann.id, "company_id": self.company.id, "token": "easy"}
        )
        self.assertGreater(len(link.token), 40)
        self.assertEqual(str(link.date_end), "2030-02-01")
        with self.assertRaises(UserError):
            link.token = "easy"


@tagged("post_install", "-at_install")
class TestLinkPage(HttpCase):
    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.company.pan_planning_links = True
        self.person = (
            self.env["hr.employee"]
            .create({"name": "Linda Link", "company_id": self.company.id})
            .resource_id
        )
        start = fields.Datetime.now() + timedelta(days=2)
        self.shifts = self.env["pan.planning.shift"].create(
            [
                {
                    "resource_id": self.person.id,
                    "start": start + timedelta(days=n),
                    "stop": start + timedelta(days=n, hours=4),
                    "note": note,
                    "planner_note": "Only for planners",
                }
                for n, note in enumerate(["Shown", "Still a draft"])
            ]
        )
        self.shifts[0]._publish()
        self.link = self.env["pan.planning.link"].create(
            {"resource_id": self.person.id}
        )

    def get(self, link=None):
        return self.url_open(f"/planning/{link or self.link.token}")

    def test_shows_what_is_published(self):
        page = self.get()
        self.assertEqual(page.status_code, 200)
        self.assertIn("Linda Link", page.text)
        self.assertIn("Shown", page.text)
        self.assertNotIn("Still a draft", page.text)
        self.assertNotIn("Only for planners", page.text)
        self.assertEqual(page.headers["Referrer-Policy"], "no-referrer")

    def test_a_wrong_one(self):
        self.assertEqual(self.get("nothing").status_code, 404)

    def test_withdrawn(self):
        self.link.action_withdraw()
        self.assertEqual(self.get().status_code, 404)

    def test_ended(self):
        self.link.date_end = fields.Date.today() - timedelta(days=2)
        self.assertEqual(self.get().status_code, 404)

    def test_switched_off(self):
        self.company.pan_planning_links = False
        self.assertEqual(self.get().status_code, 404)

    def test_somebody_who_left(self):
        self.person.employee_id.action_archive()
        self.assertEqual(self.get().status_code, 404)
