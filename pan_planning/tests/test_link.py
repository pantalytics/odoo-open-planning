# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, tagged
from odoo.tools import mute_logger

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

    def make_link(self, resource):
        self.company.pan_planning_links = True
        return self.env["pan.planning.link"].create({"resource_id": resource.id})

    def other_company(self):
        return self.env["res.company"].create(
            {"name": "Other", "pan_planning_links": True}
        )

    def test_is_of_the_company_of_the_person(self):
        """Also when the planner works in another one at the moment."""
        other = self.other_company()
        self.planner.company_ids |= other
        self.company.pan_planning_links = True
        self.published(self.ann, "2030-01-07 08:00", "17:00")
        Link = self.env["pan.planning.link"].with_user(self.planner)
        link = Link.with_context(
            allowed_company_ids=[other.id, self.company.id]
        ).create({"resource_id": self.ann.id})
        self.assertEqual(link.company_id, self.company)
        self.assertEqual(len(link.sudo()._get_shifts()), 1)

    def test_a_planner_sees_those_of_their_company(self):
        other = self.other_company()
        stranger = self.env["resource.resource"].create(
            {"name": "Stranger", "company_id": other.id}
        )
        mine, theirs = self.make_link(self.ann), self.make_link(stranger)
        links = self.env["pan.planning.link"].with_user(self.planner)
        self.assertEqual(links.search([]) & (mine | theirs), mine)
        with (
            self.assertRaises(AccessError),
            mute_logger("odoo.addons.base.models.ir_rule"),
        ):
            theirs.with_user(self.planner).read(["url"])

    def test_shows_the_shifts_of_its_company(self):
        """Somebody of no company can work for two."""
        other = self.other_company()
        temp = self.env["resource.resource"].create(
            {"name": "Temp", "company_id": False, "tz": "UTC"}
        )
        link = self.make_link(temp)
        mine = self.published(temp, "2030-01-07 08:00", "17:00")
        theirs = mine.sudo().copy({"company_id": other.id, "state": "published"})
        self.assertEqual(theirs.company_id, other)
        shown = link.sudo()._get_shifts().shift_id
        self.assertIn(mine, shown)
        self.assertNotIn(theirs, shown)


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

    def test_shows_it_as_it_was_sent(self):
        self.shifts[0].write({"note": "Not sent yet"})
        self.assertIn("Shown", self.get().text)
        self.assertNotIn("Not sent yet", self.get().text)
        self.shifts[0].unlink()
        self.assertIn("Shown", self.get().text)

    def test_in_the_language_of_who_reads_it(self):
        self.env["res.lang"]._activate_lang("nl_NL")
        self.env["ir.module.module"]._load_module_terms(["pan_planning"], ["nl_NL"])
        self.person.employee_id.lang = "nl_NL"
        page = self.get().text
        self.assertIn('lang="nl-NL"', page)
        self.assertIn("<title>Rooster</title>", page.replace("\n", ""))
        self.shifts.unlink()
        self.env["pan.planning.cancelled"].search([]).unlink()
        self.assertIn("Geen diensten", self.get().text)

    def test_a_wrong_one(self):
        self.assertEqual(self.get("nothing").status_code, 404)

    def test_says_so_and_no_more(self):
        """A stranger who guesses reads the same as somebody whose link has ended or is withdrawn."""

        def words(page):
            return re.sub(r'csrf_token: "\w+"', "", page.text)

        guessed = self.get("nothing")
        self.assertIn("This link does not work.", guessed.text)
        self.assertEqual(guessed.headers["Referrer-Policy"], "no-referrer")
        self.link.date_end = fields.Date.today() - timedelta(days=2)
        ended = self.get()
        self.link.action_withdraw()
        for page in (ended, self.get()):
            self.assertEqual((page.status_code, words(page)), (404, words(guessed)))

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
