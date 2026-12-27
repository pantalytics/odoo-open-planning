# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging

from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, tagged
from odoo.tools import mute_logger

from ..controllers.log import HideToken
from .common import PlanningCase


def unfold(text):
    return text.replace("\r\n ", "")


def events(text):
    """``[{name: value}]`` of a calendar, still escaped."""
    parts = unfold(text).split("BEGIN:VEVENT\r\n")[1:]
    return [
        dict(
            line.split(":", 1) for line in part.split("\r\nEND:VEVENT")[0].split("\r\n")
        )
        for part in parts
    ]


class FeedCase(PlanningCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.write({"pan_planning_feed": True, "pan_planning_links": True})
        cls.tom = cls.make_person("Tom", cls.bar, user=False)

    def feed(self, person):
        """What the button gives, of who has a login or not."""
        feeds, user = self.env["pan.planning.feed"], person.user_id
        if not user:
            return feeds._get_or_make(person, self.company)
        action = (
            self.env["pan.planning.schedule"].with_user(user).action_add_to_calendar()
        )
        return feeds.with_user(user).browse(action["res_id"])

    def link(self, person):
        return self.env["pan.planning.link"].create({"resource_id": person.id})

    def read(self, feed):
        return feed.sudo()._get_calendar()[0]


@tagged("post_install", "-at_install")
class TestFeed(FeedCase):
    def test_holds_what_the_schedule_shows(self):
        shift = self.published(
            self.ann,
            "2030-01-07 08:00",
            "17:00",
            note="Bring keys",
            role_id=self.bar.id,
        )
        self.shift(self.ann, "2030-01-08 08:00", "17:00", note="Still a draft")
        self.published(self.bob, "2030-01-07 08:00", "17:00", note="Of Bob")
        self.published(None, "2030-01-09 08:00", "17:00", note="Open")
        feed = self.feed(self.ann)
        (event,) = events(self.read(feed))
        self.assertEqual(event["DTSTART"], "20300107T070000Z")
        self.assertEqual(event["DTEND"], "20300107T160000Z")
        self.assertEqual(
            (event["SUMMARY"], event["DESCRIPTION"]), ("Bar", "Bring keys")
        )
        # As it was sent, and the same event for the app, until the planner publishes.
        number, tag = event["UID"], feed.sudo()._get_calendar()[1]
        shift.write({"stop": self.at("2030-01-07 18:00"), "note": "Secret"})
        self.assertEqual(events(self.read(feed)), [event])
        self.assertEqual(feed.sudo()._get_calendar()[1], tag)
        shift._publish()
        (event,) = events(self.read(feed))
        self.assertEqual(
            (event["UID"], event["DTEND"], event["DESCRIPTION"]),
            (number, "20300107T170000Z", "Secret"),
        )
        self.assertNotEqual(feed.sudo()._get_calendar()[1], tag)
        shift.unlink()
        self.assertEqual(events(self.read(feed)), [event], "not told yet, same UID")
        cancelled = self.env["pan.planning.cancelled"].search(
            [("resource_id", "=", self.ann.id)]
        )
        self.Shift._publish(cancelled.with_user(self.planner))
        self.assertEqual(events(self.read(feed)), [])

    def test_a_month_back_and_a_year_ahead(self):
        for day in ("2029-11-20", "2029-12-10", "2030-12-20", "2031-02-01"):
            self.published(self.ann, f"{day} 08:00", "17:00", note=day)
        found = [
            event["DESCRIPTION"] for event in events(self.read(self.feed(self.ann)))
        ]
        self.assertEqual(found, ["2029-12-10", "2030-12-20"])

    def test_text_is_escaped_and_folded(self):
        note = "a;b,c\\d\r\nEND:VEVENT\nX\x01\x1f\u2028" + "é€😀" * 60
        self.published(self.ann, "2030-01-07 08:00", "17:00", note=note)
        text = self.read(self.feed(self.ann))
        self.assertTrue(text.endswith("END:VCALENDAR\r\n"))
        for line in text.split("\r\n"):
            self.assertLessEqual(len(line.encode()), 75, line)
            self.assertNotRegex(line, r"[\x00-\x1f\u2028]")
        self.assertEqual(text.count("\r\nEND:VEVENT"), 1, "not one of the note")
        (event,) = events(text)
        self.assertEqual(
            event["DESCRIPTION"],
            "a\\;b\\,c\\\\d\\nEND:VEVENT\\nX   " + "é€😀" * 60,
        )

    def test_in_the_language_of_who_reads_it(self):
        self.env["res.lang"]._activate_lang("nl_NL")
        self.bar.with_context(lang="nl_NL").name = "Tapkast"
        self.published(self.tom, "2030-01-07 08:00", "17:00", role_id=self.bar.id)
        feed = self.feed(self.tom)
        (event,) = events(self.read(feed))
        self.assertEqual(event["SUMMARY"], "Bar")
        self.tom.employee_id.lang = "nl_NL"
        (event,) = events(self.read(feed))
        self.assertEqual(event["SUMMARY"], "Tapkast")

    def test_one_address_until_it_is_renewed(self):
        feed = self.feed(self.ann)
        self.assertEqual(self.feed(self.ann), feed)
        old = feed.sudo().token
        self.assertGreater(len(old), 40)
        feeds = self.env["pan.planning.feed"]
        self.assertEqual(feeds._get_by_token(old).resource_id, self.ann)
        feed.action_renew()
        self.assertFalse(feeds._get_by_token(old))
        new = self.feed(self.ann)
        self.assertEqual(feeds._get_by_token(new.sudo().token), new.sudo())
        new.action_withdraw()
        self.assertFalse(feeds.search([("resource_id", "=", self.ann.id)]))

    def test_nobody_else_touches_it(self):
        feed = self.feed(self.ann)
        link_made = self.feed(self.tom)
        manager = self.make_user("manager", "pan_planning.group_manager")
        for user in (self.bob.user_id, self.planner, manager):
            theirs = self.env["pan.planning.feed"].with_user(user)
            self.assertFalse(theirs.search([]))
            for name in (
                "action_renew",
                "action_withdraw",
                "action_google",
                "action_other_app",
            ):
                for one in (feed, link_made):
                    with (
                        self.assertRaises(AccessError),
                        mute_logger("odoo.addons.base.models.ir_rule"),
                    ):
                        getattr(theirs.browse(one.id), name)()
        for act in (
            lambda: feed.write({"user_id": self.bob.user_id.id}),
            lambda: feed.copy(),
            lambda: feed.unlink(),
        ):
            with (
                self.assertRaises(AccessError),
                mute_logger("odoo.addons.base.models.ir_model"),
            ):
                act()

    def test_when_it_ends(self):
        def is_open(feed):
            return bool(self.env["pan.planning.feed"]._get_by_token(feed.sudo().token))

        ann, tom, bob = (self.feed(who) for who in (self.ann, self.tom, self.bob))
        for feed in (ann, tom, bob):
            self.assertTrue(is_open(feed))
        self.company.pan_planning_links = False
        self.assertEqual([is_open(ann), is_open(tom)], [True, False])
        self.company.write({"pan_planning_links": True, "pan_planning_feed": False})
        self.assertEqual([is_open(ann), is_open(tom)], [False, False])
        with self.assertRaises(UserError):
            self.feed(self.ann)
        self.company.pan_planning_feed = True
        self.assertEqual([is_open(ann), is_open(tom)], [True, True])
        self.ann.user_id.active = False
        self.bob.employee_id.action_archive()
        self.assertEqual([is_open(ann), is_open(bob)], [False, False])
        self.tom.employee_id.action_archive()
        self.assertFalse(is_open(tom))

    def test_ends_with_the_login_it_was_made_with(self):
        feed = self.feed(self.ann).sudo()
        self.assertTrue(feed._is_open())
        self.ann.user_id = False
        self.assertFalse(feed._is_open())

    def test_ends_with_a_link_that_is_withdrawn(self):
        """Who had the link may have seen the address. One that ends by itself says nothing of the kind."""
        first, second = self.link(self.tom), self.link(self.tom)
        feed = self.feed(self.tom)
        first.date_end = "2029-12-01"
        self.assertTrue(feed.exists())
        second.with_user(self.planner).action_withdraw()
        self.assertFalse(feed.exists())
        feed = self.feed(self.tom)
        self.link(self.tom).with_user(self.planner).unlink()
        self.assertFalse(feed.exists())

    def test_goes_on_when_an_ended_link_is_cleaned_up(self):
        old, new = self.link(self.tom), self.link(self.tom)
        withdrawn = self.link(self.tom)
        withdrawn.action_withdraw()
        old.date_end = "2030-01-01"
        feed = self.feed(self.tom)
        old.action_withdraw()
        (old | withdrawn).unlink()
        self.assertTrue(feed.exists())
        # Off for a moment is not ended: the secret may be out all the same.
        self.company.pan_planning_links = False
        new.unlink()
        self.assertFalse(feed.exists())

    def test_who_may_see_the_page_may_have_the_feed(self):
        """An employee whose user is archived gets a link; one made with that login has ended with it."""
        by_login = self.feed(self.ann).sudo()
        self.ann.user_id.active = False
        link = self.link(self.ann)
        feed = self.env["pan.planning.feed"]._get_or_make(self.ann, self.company)
        self.assertEqual(
            [link._is_open(), feed._is_open(), by_login._is_open()], [True, True, False]
        )
        self.ann.employee_id.action_archive()
        self.assertEqual([link._is_open(), feed._is_open()], [False, False])

    def test_in_the_company_one_works_for(self):
        user = self.ann.user_id
        other = self.env["res.company"].create({"name": "Second"})
        user.company_ids |= other
        view = self.env.ref("pan_planning.shift_employee_kanban")
        for ids in ([self.company.id, other.id], [other.id, self.company.id]):
            schedule = (
                self.env["pan.planning.schedule"]
                .with_user(user)
                .with_context(allowed_company_ids=ids)
            )
            self.assertIn("action_add_to_calendar", schedule.get_view(view.id)["arch"])
            feed_id = schedule.action_add_to_calendar()["res_id"]
            feed = self.env["pan.planning.feed"].browse(feed_id)
            self.assertEqual(feed.company_id, self.company)
        only = schedule.with_context(allowed_company_ids=other.ids)
        with self.assertRaisesRegex(UserError, "not an employee of Second"):
            only.action_add_to_calendar()

    def test_the_button_is_there_when_the_company_wants_it(self):
        def has_button():
            schedule = self.env["pan.planning.schedule"].with_user(self.ann.user_id)
            view = self.env.ref("pan_planning.shift_employee_kanban")
            return "action_add_to_calendar" in schedule.get_view(view.id)["arch"]

        self.assertTrue(has_button())
        self.company.pan_planning_feed = False
        self.assertFalse(has_button())

    def test_for_employees_only(self):
        with self.assertRaisesRegex(UserError, "not an employee"):
            self.env["pan.planning.schedule"].with_user(
                self.planner
            ).action_add_to_calendar()

    def test_the_log_does_not_tell(self):
        feed = self.feed(self.ann).sudo()
        for path in (feed._get_path(), self.link(self.tom)._get_path() + "/take"):
            for logger in ("werkzeug", "odoo.http"):
                with self.assertLogs(logger, "WARNING") as logs:
                    logging.getLogger(logger).warning('"%s" %s', f"GET {path}", 200)
                self.assertNotIn(path, logs.output[0])
                self.assertIn("/planning/", logs.output[0])
        self.assertTrue(
            any(isinstance(f, HideToken) for f in logging.getLogger("werkzeug").filters)
        )


@tagged("post_install", "-at_install")
class TestFeedHttp(HttpCase, FeedCase):
    """With the real clock: the server does not see the one of the tests."""

    def get(self, feed, **kwargs):
        return self.url_open(feed.sudo()._get_path(), **kwargs)

    def test_a_calendar_app_reads_it(self):
        self.published(self.ann, "2030-01-07 08:00", "17:00")
        feed = self.feed(self.ann)
        page = self.get(feed)
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.headers["Content-Type"], "text/calendar; charset=utf-8")
        self.assertEqual(page.headers["Cache-Control"], "private, no-cache")
        self.assertNotIn("Set-Cookie", page.headers)
        self.assertEqual(len(events(page.text)), 1)
        head = self.get(feed, method="HEAD")
        self.assertEqual((head.status_code, head.content), (200, b""))
        self.assertEqual(head.headers["ETag"], page.headers["ETag"])
        same = self.get(feed, headers={"If-None-Match": page.headers["ETag"]})
        self.assertEqual((same.status_code, same.content), (304, b""))
        self.published(self.ann, "2030-01-08 08:00", "17:00")
        newer = self.get(feed, headers={"If-None-Match": page.headers["ETag"]})
        self.assertEqual((newer.status_code, len(events(newer.text))), (200, 2))

    def test_a_wrong_one(self):
        feed, link = self.feed(self.ann).sudo(), self.link(self.tom)
        for path in (
            "/planning/calendar/nothing.ics",
            "/planning/calendar/%00.ics",
            f"/planning/calendar/{'A' * 43}.ics",
            f"/planning/calendar/{feed.token[:-1]}.ics",
            # One secret does not open the other door.
            f"/planning/calendar/{link.token}.ics",
            f"/planning/{feed.token}",
        ):
            self.assertEqual(self.url_open(path).status_code, 404, path)
        self.assertEqual(self.get(feed, method="POST").status_code, 405)
        self.company.pan_planning_feed = False
        self.assertEqual(self.get(feed).status_code, 404)
        self.company.pan_planning_feed = True
        self.assertEqual(self.get(feed).status_code, 200)
        path = feed._get_path()
        self.feed(self.ann).action_withdraw()
        self.assertEqual(self.url_open(path).status_code, 404)
