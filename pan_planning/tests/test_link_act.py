# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re

from odoo.exceptions import UserError
from odoo.http import Request
from odoo.tests import HttpCase, tagged
from odoo.tools import mute_logger

from .common import PlanningCase


class LinkCase(PlanningCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.write(
            {
                "pan_planning_links": True,
                "pan_planning_link_act": True,
                "pan_planning_change": "swap",
                "pan_planning_feed": True,
            }
        )
        cls.tom = cls.make_person("Tom", cls.bar, user=False)
        cls.link = cls.env["pan.planning.link"].create({"resource_id": cls.tom.id})

    def act(self, what, shift):
        """As the page does: with all rights, as nobody."""
        link = self.link.with_user(self.env.ref("base.public_user")).sudo()
        return link.with_company(self.company)._act(what, str(shift.id * 2))


@tagged("post_install", "-at_install")
class TestLinkAct(LinkCase):
    """The rules of My Schedule, for who has no login."""

    def told(self, act):
        before = self.env["mail.notification"].search([])
        act()
        found = self.env["mail.notification"].search([]) - before
        return [
            (
                note.res_partner_id,
                note.mail_message_id.author_id,
                note.mail_message_id.subject,
            )
            for note in found
        ]

    def test_take(self):
        shift = self.published(None, "2030-01-07 08:00", "17:00", role_id=self.bar.id)
        when = "the shift of Monday 7 January, 08:00 AM - 05:00 PM"
        self.assertEqual(
            self.told(lambda: self.act("take", shift)),
            [
                (
                    self.planner.partner_id,
                    self.tom.employee_id.work_contact_id,
                    f"Tom took {when}",
                )
            ],
        )
        self.assertEqual((shift.resource_id, shift.to_resend), (self.tom, False))
        with self.assertRaisesRegex(UserError, "not free any more"):
            self.act("take", shift)

    def test_takes_only_what_fits(self):
        other = self.env["res.company"].create(
            {
                "name": "Other",
                "pan_planning_links": True,
                "pan_planning_link_act": True,
            }
        )
        kitchen = self.published(
            None, "2030-01-07 08:00", "17:00", role_id=self.kitchen.id
        )
        past = self.published(None, "2030-01-02 08:00", "09:30")
        draft = self.shift(None, "2030-01-07 08:00", "17:00")
        bobs = self.published(self.bob, "2030-01-07 08:00", "17:00")
        theirs = draft.sudo().copy({"company_id": other.id, "state": "published"})
        self.assertEqual(theirs.company_id, other)
        for shift in (kitchen, past, draft, bobs, theirs):
            with self.assertRaisesRegex(UserError, "not free any more"):
                self.act("take", shift)
            row = self.env["pan.planning.schedule"].sudo().browse(shift.id * 2)
            with self.assertRaises(UserError):
                row._take(self.tom.sudo())
        self.assertFalse(self.link._get_offered())

    def test_takes_nothing_when_busy_or_off(self):
        free = self.published(None, "2030-01-07 08:00", "17:00")
        busy = self.shift(self.tom, "2030-01-07 16:00", "18:00")
        with self.assertRaisesRegex(UserError, "already have a shift"):
            self.act("take", free)
        busy.unlink()
        self.leave(self.tom, "2030-01-07 00:00", "2030-01-08 00:00")
        with self.assertRaisesRegex(UserError, "off then"):
            self.act("take", free)

    def test_swap_and_keep(self):
        shift = self.published(self.tom, "2030-01-07 08:00", "17:00")
        bobs = self.published(self.bob, "2030-01-08 08:00", "17:00")
        for what in ("swap", "keep", "give_back"):
            with self.assertRaisesRegex(UserError, "not yours any more"):
                self.act(what, bobs)
        with self.assertRaisesRegex(UserError, "not yours any more"):
            self.act("keep", shift)
        self.act("swap", shift)
        self.assertEqual((shift.resource_id, shift.swap_requested), (self.tom, True))
        self.act("keep", shift)
        self.assertFalse(shift.swap_requested)
        self.act("swap", shift)
        self.bob.pan_role_ids |= self.bar
        with self.mails() as mails:
            self.seen(self.bob, shift).action_take()
        (mail,) = [mail for mail in mails if mail.email_to]
        self.assertEqual(mail.email_to, "tom@example.com")
        self.assertIn(self.link.token, mail.body_html, "no login, so the link")
        self.assertNotIn("/odoo/my-schedule", mail.body_html)

    def test_takes_the_swap_of_a_colleague(self):
        shift = self.published(self.ann, "2030-01-07 08:00", "17:00")
        self.assertNotIn(shift, self.link._get_offered().shift_id)
        self.seen(self.ann, shift).action_ask_swap()
        self.assertEqual(self.link._get_offered().shift_id, shift)
        with self.mails() as mails:
            self.act("take", shift)
        self.assertEqual(shift.resource_id, self.tom)
        (mail,) = [mail for mail in mails if mail.email_to]
        self.assertEqual(mail.email_to, "ann@example.com")
        self.assertIn("plan@example.com", mail.reply_to, "not the public user")

    def test_give_back(self):
        soon = self.published(self.tom, "2030-01-04 08:00", "17:00")
        later = self.published(self.tom, "2030-01-07 08:00", "17:00")
        with self.assertRaisesRegex(UserError, "cannot give back"):
            self.act("give_back", later)
        self.company.write(
            {"pan_planning_change": "give_back", "pan_planning_change_days": 3}
        )
        with self.assertRaisesRegex(UserError, "cannot give back"):
            self.act("give_back", soon)
        self.act("give_back", later)
        self.assertEqual((later.resource_id.id, later.role_id), (False, self.bar))


@tagged("post_install", "-at_install")
class TestLinkMail(LinkCase):
    def mailed(self, *shifts, **values):
        """The body of each mail of a Publish, by address."""
        with self.mails() as mails:
            self.Shift.union(*shifts)._publish(**values)
        return {mail.email_to: mail.body_html for mail in mails}

    def links(self):
        return self.env["pan.planning.link"].search([("resource_id", "=", self.tom.id)])

    def test_uses_the_link_there_is(self):
        for day in ("07", "08", "09"):
            shift = self.shift(self.tom, f"2030-01-{day} 08:00", "17:00")
            self.assertIn(self.link.url, self.mailed(shift)["tom@example.com"])
        self.assertEqual(self.links(), self.link)

    def test_makes_one_when_there_is_none(self):
        self.link.action_withdraw()
        anns = self.shift(self.ann, "2030-01-07 08:00", "17:00")
        body = self.mailed(self.shift(self.tom, "2030-01-07 08:00", "17:00"), anns)
        new = self.links()
        self.assertEqual((len(new), str(new.date_end)), (1, "2030-02-01"))
        self.assertIn(new.url, body["tom@example.com"])
        self.assertNotIn(self.link.token, body["tom@example.com"])
        self.assertIn("/odoo/my-schedule", body["ann@example.com"])
        self.assertNotIn("/planning/", body["ann@example.com"])

    def test_the_link_is_open_when_the_shift_comes(self):
        self.link.date_end = "2030-01-08"
        body = self.mailed(self.shift(self.tom, "2030-01-07 08:00", "17:00"))
        self.assertIn(self.link.url, body["tom@example.com"])
        body = self.mailed(self.shift(self.tom, "2030-01-10 08:00", "17:00"))
        self.assertNotIn(self.link.url, body["tom@example.com"])
        self.assertEqual(len(self.links()), 2)
        # Far ahead: not a new one for every mail.
        for day in ("01", "02", "03"):
            self.mailed(self.shift(self.tom, f"2030-06-{day} 08:00", "17:00"))
        self.assertEqual(len(self.links()), 2)

    def test_none_when_links_are_off(self):
        self.company.pan_planning_links = False
        body = self.mailed(self.shift(self.tom, "2030-01-07 08:00", "17:00"))
        self.assertNotIn("/planning/", body["tom@example.com"])
        self.assertEqual(self.links(), self.link)

    def test_hears_of_open_shifts_when_they_can_take_them(self):
        shift = self.shift(None, "2030-01-07 08:00", "17:00", role_id=self.bar.id)
        body = self.mailed(shift, include_open=True)
        self.assertIn(self.link.url, body["tom@example.com"])
        self.company.pan_planning_link_act = False
        shift = self.shift(None, "2030-01-08 08:00", "17:00", role_id=self.bar.id)
        self.assertEqual(
            list(self.mailed(shift, include_open=True)), ["ann@example.com"]
        )


@tagged("post_install", "-at_install")
class TestLinkForms(HttpCase, LinkCase):
    def page(self):
        page = self.url_open(self.link._get_path())
        self.csrf = re.search(r'name="csrf_token" value="(\w+)"', page.text)
        return page

    def post(self, what, shift=None, link=None, **kwargs):
        """The form of the page, sent by a browser without JavaScript."""
        if "csrf_token" not in kwargs:
            self.page()
            kwargs["csrf_token"] = self.csrf and self.csrf[1]
        data = {"shift": shift.id * 2 if shift else "", **kwargs}
        self.env.flush_all()
        page = self.url_open(f"{(link or self.link)._get_path()}/{what}", data=data)
        self.env.invalidate_all()
        return page

    def answer(self, page):
        found = re.search(r'role="status"[^>]*>([^<]*)<', page.text)
        return found and found[1].strip()

    def test_the_page(self):
        self.published(self.bob, "2030-01-07 08:00", "17:00", note="Of Bob")
        self.published(None, "2030-01-08 08:00", "17:00", role_id=self.kitchen.id)
        free = self.published(None, "2030-01-09 08:00", "17:00", note="Free one")
        mine = self.published(self.tom, "2030-01-10 08:00", "17:00")
        page = self.page()
        self.assertEqual(
            re.findall(r"/(take|swap|keep|give_back)\"", page.text), ["swap", "take"]
        )
        self.assertEqual(
            re.findall(r'name="shift" value="(\d+)"', page.text),
            [str(mine.id * 2), str(free.id * 2)],
        )
        self.assertNotIn("Of Bob", page.text)
        self.assertNotIn("Kitchen", page.text)
        self.assertEqual(page.headers["X-Frame-Options"], "DENY")
        self.company.write({"pan_planning_link_act": False, "pan_planning_feed": False})
        page = self.page()
        self.assertEqual((page.status_code, "10 January" in page.text), (200, True))
        self.assertNotIn("<form", page.text)
        self.assertNotIn("Free one", page.text)

    def test_take(self):
        shift = self.published(None, "2030-01-07 08:00", "17:00")
        page = self.post("take", shift)
        self.assertEqual(shift.resource_id, self.tom)
        self.assertEqual(self.answer(page), "This shift is yours now.")
        self.assertEqual(page.request.method, "GET", "reading again sends nothing")
        self.assertIsNone(self.answer(self.page()), "told once")

    def test_a_second_tap(self):
        """On the same shift it is no error; for another one the page waits a moment, as it slides under the finger."""
        role = self.bar.id
        shift = self.published(None, "2030-01-07 08:00", "17:00", role_id=role)
        bobs = self.published(self.bob, "2030-01-08 08:00", "17:00")
        self.assertNotIn("o_pan_planning_wait", self.page().text)
        for __ in range(2):
            page = self.post("take", shift)
            self.assertEqual(self.answer(page), "This shift is yours now.")
            self.assertRegex(
                page.text,
                r'role="status"[^/]*<div[^>]*>Monday 7 January, 08:00 AM - 05:00 PM, Bar<',
            )
            self.assertIn('class="o_pan_planning_wait"', page.text)
        page = self.post("take", bobs)
        self.assertEqual(self.answer(page), "This shift is not free any more.")
        self.assertNotIn("8 January", page.text)

    def test_the_answer_waits_for_who_reads_it(self):
        """A second tap stops the browser while it reads the page: the server gave the answer, and nobody saw it."""
        shift = self.published(None, "2030-01-07 08:00", "17:00")
        self.page()
        data = {"csrf_token": self.csrf[1], "shift": shift.id * 2}
        path = f"{self.link._get_path()}/take"
        sent = self.url_open(path, data=data, allow_redirects=False)
        for __ in range(2):
            page = self.url_open(sent.headers["Location"])
            self.assertEqual(self.answer(page), "This shift is yours now.")
        page = self.url_open(f"{self.link._get_path()}?answer=")
        self.assertIsNone(self.answer(page))

    def test_a_second_tap_is_not_sent(self):
        """Not to ask twice; the page works without it too."""
        self.published(None, "2030-01-07 08:00", "17:00")
        self.env.flush_all()
        self.browser_js(
            self.link._get_path(),
            """
            const stopped = [];
            window.addEventListener("submit", (ev) => {
                stopped.push(ev.defaultPrevented);
                ev.preventDefault();
            });
            const form = document.querySelector("form[action$='/take']");
            form.requestSubmit();
            form.requestSubmit();
            if (stopped.join() === "false,true") {
                console.log("test successful");
            } else {
                console.error(`stopped: ${stopped}`);
            }
            """,
        )

    def test_a_refusal_changes_nothing(self):
        shift = self.published(None, "2030-01-07 08:00", "17:00")
        self.shift(self.tom, "2030-01-07 08:00", "17:00")
        self.assertEqual(
            self.answer(self.post("take", shift)), "You already have a shift then."
        )
        self.assertFalse(shift.resource_id)
        for wrong in ("", "x", "9" * 40, "-1", "1 OR 1=1", "\x00"):
            token = self.csrf[1]
            page = self.url_open(
                f"{self.link._get_path()}/take",
                data={"csrf_token": token, "shift": wrong},
            )
            self.assertEqual(
                self.answer(page), "This shift is not free any more.", repr(wrong)
            )

    def test_nothing_happens_by_opening_an_address(self):
        """As a mail scanner does, with every address it finds."""
        shift = self.published(None, "2030-01-07 08:00", "17:00")
        path = self.link._get_path()
        for method in ("GET", "HEAD"):
            for what in ("take", "swap", "keep", "give_back", "calendar/add"):
                page = self.url_open(
                    f"{path}/{what}?shift={shift.id * 2}", method=method
                )
                self.assertEqual(page.status_code, 405, what)
            self.url_open(f"{path}?calendar=1&shift={shift.id * 2}", method=method)
        self.env.invalidate_all()
        self.assertFalse(shift.resource_id)
        feeds = self.env["pan.planning.feed"]
        self.assertFalse(feeds.search([("resource_id", "=", self.tom.id)]))

    def test_not_without_the_form(self):
        shift = self.published(None, "2030-01-07 08:00", "17:00")
        with mute_logger("odoo.http"):
            for values in ({"csrf_token": ""}, {"csrf_token": "0" * 40 + "o0"}):
                self.assertEqual(self.post("take", shift, **values).status_code, 400)
                self.assertEqual(self.post("calendar/add", **values).status_code, 400)
        self.assertFalse(shift.resource_id)

    def test_not_with_a_link_that_is_not_open(self):
        shift = self.published(None, "2030-01-07 08:00", "17:00")
        self.page()
        token = self.csrf[1]

        def refused(status=404):
            for what in ("take", "calendar/add"):
                page = self.post(what, shift, csrf_token=token)
                self.assertEqual(page.status_code, status, what)
            self.assertFalse(shift.resource_id)

        self.company.pan_planning_links = False
        refused()
        self.company.pan_planning_links = True
        self.link.date_end = "2020-01-01"
        refused()
        self.link.date_end = "2030-02-01"
        self.company.write({"pan_planning_link_act": False, "pan_planning_feed": False})
        refused(403)
        self.company.write({"pan_planning_link_act": True, "pan_planning_feed": True})
        self.tom.employee_id.action_archive()
        refused()
        self.tom.employee_id.action_unarchive()
        self.link.action_withdraw()
        refused()
        guessed = self.link._get_path()[:-1] + "_"
        page = self.url_open(
            f"{guessed}/take", data={"csrf_token": token, "shift": shift.id * 2}
        )
        self.assertEqual(page.status_code, 404)

    def test_a_planner_does_nothing_in_the_name_of_somebody(self):
        shift = self.published(None, "2030-01-07 08:00", "17:00")
        self.authenticate("plan_planner", "plan_planner")
        page = self.page()
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("<form", page.text)
        token = Request.csrf_token(self)
        for what in ("take", "calendar/add"):
            page = self.post(what, shift, csrf_token=token)
            self.assertEqual(page.status_code, 403)
        self.assertFalse(shift.resource_id)

    def test_the_calendar(self):
        self.published(self.tom, "2030-01-07 08:00", "17:00")
        page = self.post("calendar/add")
        feed = self.env["pan.planning.feed"].search([("resource_id", "=", self.tom.id)])
        self.assertIn(feed.url, page.text)
        self.assertRegex(page.text, r"<details[^>]*open")
        text = self.url_open(feed._get_path()).text
        self.assertEqual(text.count("BEGIN:VEVENT"), 1)
        old = feed._get_path()
        self.post("calendar/renew")
        self.assertEqual(self.url_open(old).status_code, 404)
        self.post("calendar/withdraw")
        self.assertFalse(
            self.env["pan.planning.feed"].search([("resource_id", "=", self.tom.id)])
        )
