# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import UserError
from odoo.tests import Form, tagged

from .common import PlanningCase


@tagged("post_install", "-at_install")
class TestPublish(PlanningCase):
    def wizard(self, **values):
        values = {"first_day": "2030-01-07", "last_day": "2030-01-13", **values}
        return self.env["pan.planning.publish"].with_user(self.planner).create(values)

    def opened(self, action):
        """The dialog, with the numbers it shows before anything is saved."""
        wizard = self.env["pan.planning.publish"].with_user(self.planner)
        form = Form(wizard.with_context(**action["context"]))
        shown = (form.shift_count, form.person_count)
        wizard = form.save()
        self.assertEqual(shown, (wizard.shift_count, wizard.person_count))
        return wizard

    def test_one_mail_per_person(self):
        shifts = self.shift(self.ann, "2030-01-07 08:00", "17:00", note="Bring keys")
        shifts |= self.shift(self.ann, "2030-01-08 08:00", "17:00") | self.shift(
            self.bob, "2030-01-07 08:00", "17:00"
        )
        later = self.shift(self.ann, "2030-01-14 08:00", "17:00")
        with self.mails() as mails:
            result = self.wizard(note="Have a good week").action_publish()
        self.assertEqual(
            sorted(mail.email_to for mail in mails),
            ["ann@example.com", "bob@example.com"],
        )
        body = next(
            mail.body_html for mail in mails if mail.email_to == "ann@example.com"
        )
        for text in (
            "Monday 7 January",
            "Tuesday 8 January",
            "8:00",
            "Bar",
            "Bring keys",
            "Have a good week",
        ):
            self.assertIn(text, body)
        self.assertNotIn("14 January", body)
        self.assertEqual(set(shifts.mapped("state")), {"published"})
        self.assertEqual(later.state, "draft")
        self.assertEqual(
            result["params"]["message"], "3 shifts published, 2 people mailed."
        )

    def test_history(self):
        self.shift(self.ann, "2030-01-07 08:00", "17:00")
        self.wizard().action_publish()
        sending = (
            self.env["pan.planning.sending"]
            .with_user(self.planner)
            .search([("company_id", "=", self.company.id)])
        )
        self.assertEqual(
            (sending.shift_count, str(sending.first_day)), (1, "2030-01-07")
        )
        self.assertEqual(
            (sending.line_ids.resource_id, sending.line_ids.new_count), (self.ann, 1)
        )

    def test_twice_sends_once(self):
        self.shift(self.ann, "2030-01-07 08:00", "17:00")
        self.wizard().action_publish()
        with self.mails() as mails, self.assertRaises(UserError):
            self.wizard().action_publish()
        self.assertFalse(mails)

    def test_a_change_is_marked_and_sent_as_a_change(self):
        shift = self.published(self.ann, "2030-01-07 08:00", "17:00")
        shift.planner_note = "Not for Ann"
        self.assertFalse(shift.to_resend)
        shift.write({"start": shift.start})
        self.assertFalse(shift.to_resend, "nothing changed")
        shift.start = self.at("2030-01-07 10:00")
        self.assertTrue(shift.to_resend)
        with self.mails() as mails:
            shift._publish()
        self.assertFalse(shift.to_resend)
        self.assertEqual(len(mails), 1)
        self.assertIn("Changed", mails[0].body_html)
        self.assertNotIn("Not for Ann", mails[0].body_html)

    def test_another_person(self):
        shift = self.published(self.ann, "2030-01-07 08:00", "17:00")
        shift.resource_id = self.bob
        with self.mails() as mails:
            shift._publish()
        bodies = {mail.email_to: mail.body_html for mail in mails}
        self.assertIn("Cancelled", bodies["ann@example.com"])
        self.assertIn("New", bodies["bob@example.com"])

    def test_deleted(self):
        self.published(self.ann, "2030-01-07 08:00", "17:00").unlink()
        self.shift(self.ann, "2030-01-08 08:00", "17:00").unlink()
        with self.mails() as mails:
            self.wizard().action_publish()
        self.assertEqual(len(mails), 1)
        self.assertIn("Cancelled", mails[0].body_html)
        self.assertIn("Monday 7 January", mails[0].body_html)
        self.assertNotIn("8 January", mails[0].body_html)
        with self.assertRaises(UserError):
            self.wizard().action_publish()

    def test_moved_out_of_the_period(self):
        shift = self.published(self.ann, "2030-01-07 08:00", "17:00")
        shift.write(
            {"start": self.at("2030-01-21 08:00"), "stop": self.at("2030-01-21 17:00")}
        )
        self.assertEqual(self.wizard().shift_count, 1)

    def test_back_to_draft_and_out_again(self):
        shift = self.published(self.ann, "2030-01-07 08:00", "17:00")
        shift.action_reset_to_draft()
        self.assertFalse(
            shift.with_user(self.ann.user_id).search([("id", "=", shift.id)])
        )
        with self.mails() as mails:
            shift._publish()
        self.assertIn("Changed", mails[0].body_html)

    def test_the_language_and_the_clock_of_the_reader(self):
        self.env["res.lang"]._activate_lang("nl_NL")
        self.ann.user_id.lang = "nl_NL"
        self.ann.tz = "America/New_York"
        shift = self.shift(self.ann, "2030-01-07 14:00", "20:00")
        with self.mails() as mails:
            shift._publish()
        self.assertIn("maandag 7 januari, 08:00 - 14:00", mails[0].body_html)

    def test_who_has_no_address_is_named(self):
        cas = self.make_person("Cas", user=False)
        cas.employee_id.work_email = False
        self.shift(cas, "2030-01-07 08:00", "17:00")
        wizard = self.wizard()
        self.assertEqual((wizard.without_email, wizard.person_count), ("Cas", 1))
        with self.mails() as mails:
            wizard.action_publish()
        self.assertFalse(mails)
        line = self.env["pan.planning.sending.line"].search(
            [("resource_id", "=", cas.id)]
        )
        self.assertFalse(line.is_mailed)

    def test_open_shifts_go_to_who_can_take_them(self):
        self.shift(None, "2030-01-07 08:00", "17:00", role_id=self.bar.id)
        with self.mails() as mails:
            self.wizard().action_publish()
        self.assertFalse(mails, "only when it is asked for")
        self.shift(None, "2030-01-08 08:00", "17:00", role_id=self.bar.id)
        self.shift(self.ann, "2030-01-09 08:00", "17:00")
        with self.mails() as mails:
            self.wizard(include_open=True).action_publish()
        self.assertEqual(
            [mail.email_to for mail in mails],
            ["ann@example.com"],
            "one mail, and Bob does not do the bar",
        )
        self.assertIn("Open Shifts", mails[0].body_html)

    def test_the_past_is_no_news(self):
        shift = self.shift(self.ann, "2030-01-01 08:00", "17:00")
        with self.mails() as mails:
            shift._publish()
        self.assertEqual(shift.state, "published")
        self.assertFalse(mails)

    def test_only_what_the_timeline_is_filtered_on(self):
        mine, bobs = (
            self.shift(person, "2030-01-07 08:00", "17:00")
            for person in (self.ann, self.bob)
        )
        for person in (self.ann, self.bob):
            self.published(person, "2030-01-08 08:00", "17:00").unlink()
        context = {
            "pan_gantt_first_day": "2030-01-07",
            "pan_gantt_last_day": "2030-01-13",
            "pan_gantt_domain": [["resource_id", "ilike", "ann"]],
        }
        action = self.Shift.with_context(**context).action_publish()
        wizard = self.opened(action)
        self.assertEqual((wizard.shift_count, wizard.person_count), (1, 1))
        with self.mails() as mails:
            wizard.action_publish()
        self.assertEqual([mail.email_to for mail in mails], ["ann@example.com"])
        self.assertEqual((mine.state, bobs.state), ("published", "draft"))

    def test_chosen_ones(self):
        one, other = (
            self.shift(self.ann, f"2030-01-0{day} 08:00", "17:00") for day in (7, 8)
        )
        action = one.action_publish()
        self.opened(action).action_publish()
        self.assertEqual((one.state, other.state), ("published", "draft"))
