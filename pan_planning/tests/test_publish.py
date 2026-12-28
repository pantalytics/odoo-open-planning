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
            result["params"]["message"], "Shifts published: 3. People mailed: 2."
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

    def sees(self, person):
        """What a person sees in their schedule: when, which role, the note."""
        return [
            (str(row.start)[:16], row.role_id.name, row.note or "")
            for row in self.seen(person).search([("user_id", "=", person.user_id.id)])
        ]

    def test_a_change_is_seen_once_it_is_published(self):
        """Whatever the planner does with it: who had it sees it as it was, who gets it sees nothing."""
        was = [("2030-01-07 07:00", "Bar", "Bring keys")]
        changes = {
            "moved": lambda shift: shift.write({"start": self.at("2030-01-07 10:00")}),
            "role": lambda shift: shift.write({"role_id": self.kitchen.id}),
            "note": lambda shift: shift.write({"note": "No keys"}),
            "hours": lambda shift: shift.write({"allocated_percentage": 50}),
            "given to Bob": lambda shift: shift.write({"resource_id": self.bob.id}),
            "open": lambda shift: shift.write({"resource_id": False}),
            "draft": lambda shift: shift.action_reset_to_draft(),
            "draft, moved": lambda shift: (
                shift.action_reset_to_draft(),
                shift.write({"start": self.at("2030-01-07 10:00")}),
            ),
            "deleted": lambda shift: shift.unlink(),
        }
        for name, change in changes.items():
            with self.subTest(name):
                shift = self.published(
                    self.ann, "2030-01-07 08:00", "17:00", note="Bring keys"
                )
                hours = self.seen(self.ann).search([]).allocated_hours
                change(shift)
                self.assertEqual(self.sees(self.ann), was)
                self.assertEqual(self.seen(self.ann).search([]).allocated_hours, hours)
                self.assertFalse(self.seen(self.bob).search([]))
                self.wizard().action_publish()
                self.assertNotEqual(
                    (
                        self.sees(self.ann),
                        self.seen(self.ann).search([]).allocated_hours,
                    )
                    if name != "draft"
                    else None,
                    (was, hours),
                )
                self.Shift.search([]).unlink()
                self.env["pan.planning.cancelled"].search([]).unlink()

    def test_what_is_changed_or_reset_cannot_be_taken_or_given_back(self):
        self.company.pan_planning_change = "give_back"
        free = self.published(None, "2030-01-08 08:00", "17:00")
        mine = self.published(self.ann, "2030-01-07 08:00", "17:00")
        self.assertTrue(self.seen(self.ann, free).can_take)
        self.assertTrue(self.seen(self.ann, mine).can_give_back)
        free.action_reset_to_draft()
        mine.start = self.at("2030-01-07 10:00")
        self.assertFalse(self.seen(self.ann, free).can_take)
        self.assertFalse(self.seen(self.ann, mine).can_give_back)
        with self.assertRaises(UserError):
            self.seen(self.ann, free).action_take()
        with self.assertRaises(UserError):
            self.seen(self.ann, mine).action_give_back()

    def test_back_to_draft_and_out_again(self):
        shift = self.published(self.ann, "2030-01-07 08:00", "17:00")
        shift.action_reset_to_draft()
        with self.mails() as mails:
            shift._publish()
        self.assertFalse(mails, "it is what Ann was told")
        shift.action_reset_to_draft()
        shift.unlink()
        with self.mails() as mails:
            self.wizard().action_publish()
        self.assertIn("Cancelled", mails[0].body_html)

    def test_a_changed_shift_is_mailed_with_what_it_was(self):
        shift = self.published(self.ann, "2030-01-07 08:00", "17:00", note="Bring keys")
        shift.write({"start": self.at("2030-01-07 10:00"), "role_id": self.kitchen.id})
        with self.mails() as mails:
            shift._publish()
        text = mails[0].body_html
        self.assertIn("Monday 7 January, 10:00 AM - 05:00 PM", text)
        self.assertIn("Was: Monday 7 January, 08:00 AM - 05:00 PM, Bar", text)
        shift.note = False
        with self.mails() as mails:
            shift._publish()
        text = mails[0].body_html
        self.assertIn("Was: Bring keys", " ".join(text.split()))
        shift.allocated_percentage = 50
        with self.mails() as mails:
            shift._publish()
        self.assertIn(
            "Was: 06:00 hours",
            " ".join(mails[0].body_html.split()),
        )

    def test_changed_and_changed_back_is_no_news(self):
        shift = self.published(self.ann, "2030-01-07 08:00", "17:00")
        start = shift.start
        shift.start = self.at("2030-01-07 10:00")
        self.assertTrue(shift.to_resend)
        shift.start = start
        self.assertFalse(shift.to_resend)
        with self.mails() as mails:
            shift._publish()
        self.assertFalse(mails)
        shift.resource_id = self.bob
        shift.resource_id = self.ann
        self.assertFalse(shift.to_resend)

    def test_moved_to_the_past(self):
        shift = self.published(self.ann, "2030-01-07 08:00", "17:00")
        shift.write(
            {"start": self.at("2030-01-01 08:00"), "stop": self.at("2030-01-01 17:00")}
        )
        with self.mails() as mails:
            shift._publish()
        self.assertIn("Monday 7 January", mails[0].body_html)

    def test_marked_by_another_system(self):
        """As Migrate writes a shift that was changed and not sent: what was sent is not known."""
        shift = self.shift(self.ann, "2030-01-07 08:00", "17:00")
        self.env.flush_all()
        self.env.cr.execute(
            """UPDATE pan_planning_shift SET state = 'published', to_resend = TRUE, sent_company_id = company_id,
                      sent_resource_id = resource_id, sent_start = start, sent_stop = stop, sent_role_id = role_id,
                      sent_note = note, sent_hours = allocated_hours, sent_properties = properties
                WHERE id = %s""",
            [shift.id],
        )
        self.env.invalidate_all()
        self.assertEqual(self.sees(self.ann), [("2030-01-07 07:00", "Bar", "")])
        with self.mails() as mails:
            shift._publish()
        self.assertIn("Changed", mails[0].body_html)
        self.assertNotIn("Was:", mails[0].body_html)

    def test_who_left_hears_nothing(self):
        self.published(self.ann, "2030-01-07 08:00", "17:00")
        self.ann.employee_id.action_archive()
        with self.mails() as mails:
            self.wizard().action_publish()
        self.assertFalse(mails)

    def test_a_deleted_person_leaves_no_open_shift_behind(self):
        machine = self.env["resource.resource"].create(
            {
                "name": "Lathe",
                "resource_type": "material",
                "company_id": self.company.id,
            }
        )
        shift = self.published(machine, "2030-01-07 08:00", "17:00")
        shift.write({"resource_id": self.bob.id})
        machine.unlink()
        self.assertFalse(self.seen(self.ann).search([]))
        self.assertFalse(shift.sent_start)

    def test_the_language_and_the_clock_of_the_reader(self):
        self.env["res.lang"]._activate_lang("nl_NL")
        self.env["ir.module.module"]._load_module_terms(["pan_planning"], ["nl_NL"])
        self.ann.user_id.lang = "nl_NL"
        self.ann.tz = "America/New_York"
        shift = self.shift(self.ann, "2030-01-07 14:00", "20:00")
        with self.mails() as mails:
            shift._publish()
        self.assertEqual(mails[0].subject, "Je rooster")
        for text in (
            "Hallo Ann",
            ">Nieuw<",
            "maandag 7 januari, 08:00 - 14:00",
            "Rooster openen",
        ):
            self.assertIn(text, mails[0].body_html)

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

    def test_open_shifts_are_mailed_in_their_own_company(self):
        other = self.env["res.company"].create({"name": "Other"})
        cas = self.make_person("Cas")
        cas.employee_id.write({"company_id": other.id})
        self.assertEqual(cas.company_id, other)
        self.shift(None, "2030-01-07 08:00", "17:00")
        with self.mails() as mails:
            self.wizard(include_open=True).action_publish()
        self.assertEqual(
            sorted(mail.email_to for mail in mails),
            ["ann@example.com", "bob@example.com"],
        )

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

    def test_who_gets_the_mail_about_open_shifts_is_counted(self):
        self.shift(None, "2030-01-07 08:00", "17:00", role_id=self.bar.id)
        self.shift(None, "2030-01-08 08:00", "17:00")
        wizard = self.wizard(include_open=True)
        self.assertEqual((wizard.open_count, wizard.person_count), (2, 2))
        self.bob.employee_id.work_email = self.bob.user_id.email = False
        wizard.invalidate_recordset()
        self.assertEqual(wizard.without_email, "Bob")
        wizard.include_open = False
        self.assertEqual(wizard.person_count, 0)

    def test_a_closed_account_gets_the_link(self):
        """My Schedule needs a login that works."""
        self.company.pan_planning_links = True
        link = self.env["pan.planning.link"].create({"resource_id": self.ann.id})
        with self.mails() as mails:
            self.published(self.ann, "2030-01-07 08:00", "17:00")
        self.assertIn("/odoo/my-schedule", mails[0].body_html)
        self.ann.user_id.active = False
        with self.mails() as mails:
            self.published(self.ann, "2030-01-08 08:00", "17:00")
        self.assertIn(link.url, mails[0].body_html)
