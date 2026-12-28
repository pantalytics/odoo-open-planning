# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from lxml import etree

from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged
from odoo.tools import mute_logger

from .common import PlanningCase


@tagged("post_install", "-at_install")
class TestEmployee(PlanningCase):
    def as_ann(self, shift):
        return self.seen(self.ann, shift)

    def test_sees_own_and_open_ones_that_are_published(self):
        mine = self.published(self.ann, "2030-01-07 08:00", "17:00")
        free = self.published(None, "2030-01-08 08:00", "17:00")
        bobs = self.published(self.bob, "2030-01-07 08:00", "17:00")
        self.shift(self.ann, "2030-01-09 08:00", "17:00")
        self.shift(None, "2030-01-09 08:00", "17:00")
        self.assertEqual(self.seen(self.ann).search([]), self.as_ann(mine | free))
        self.company.pan_planning_open_all = True
        self.assertEqual(
            self.seen(self.ann).search([]), self.as_ann(mine | bobs | free)
        )

    def test_the_menu_everybody(self):
        menu = self.env.ref("pan_planning.menu_everybody")

        def menus():
            return self.env["ir.ui.menu"].with_user(self.ann.user_id).load_menus(False)

        self.assertNotIn(menu.id, menus())
        self.company.pan_planning_open_all = True
        self.assertIn(menu.id, menus())

    def test_says_which_shift(self):
        """Also when it is gone from the screen, and in the words and the time of who asks."""
        self.company.pan_planning_change = "give_back"
        shift = self.published(None, "2030-01-07 08:00", "17:00", role_id=self.bar.id)
        for name, title in (
            ("action_take", "This shift is yours now."),
            ("action_give_back", "You gave back this shift."),
        ):
            action = getattr(self.as_ann(shift), name)()
            self.assertEqual(action["tag"], "pan_planning.shift_done")
            self.assertEqual(
                action["params"],
                {
                    "title": title,
                    "message": "Monday 7 January, 08:00 AM - 05:00 PM, Bar",
                },
            )

    def test_the_details_on_a_phone(self):
        """No ribbon over the time of the shift, and no rows without anything in them."""
        view = self.env.ref("pan_planning.shift_employee_form")
        arch = etree.fromstring(self.seen(self.ann).get_view(view.id)["arch"])
        self.assertFalse(arch.xpath("//widget[@name='web_ribbon']"))
        for field in arch.xpath("//group/field[@name != 'properties']"):
            if field.get("name") != "allocated_hours":
                self.assertEqual(field.get("invisible"), f"not {field.get('name')}")

    def test_take(self):
        shift = self.published(None, "2030-01-07 08:00", "17:00", role_id=self.bar.id)
        self.assertTrue(self.as_ann(shift).can_take)
        with self.mails() as mails:
            self.as_ann(shift).action_take()
        self.assertEqual(
            (shift.resource_id, shift.state, shift.to_resend),
            (self.ann, "published", False),
        )
        self.assertEqual(
            [mail.email_to for mail in mails if mail.email_to], [], "nobody lost it"
        )
        with self.assertRaises(UserError):
            self.seen(self.bob, shift).action_take()
        self.assertEqual(shift.resource_id, self.ann)
        with self.assertRaises(UserError):
            self.wizard_finds_nothing()

    def wizard_finds_nothing(self):
        values = {"first_day": "2030-01-07", "last_day": "2030-01-13"}
        self.env["pan.planning.publish"].with_user(self.planner).create(
            values
        ).action_publish()

    def test_takes_only_what_fits(self):
        other_role = self.published(
            None, "2030-01-07 08:00", "17:00", role_id=self.kitchen.id
        )
        past = self.published(None, "2030-01-02 08:00", "09:30")
        draft = self.shift(None, "2030-01-07 08:00", "17:00")
        bobs = self.published(self.bob, "2030-01-07 08:00", "17:00")
        for shift in (other_role, past):
            with self.assertRaises(UserError):
                self.as_ann(shift).action_take()
        for shift in (draft, bobs):
            with (
                self.assertRaises(AccessError),
                mute_logger("odoo.addons.base.models.ir_rule"),
            ):
                self.as_ann(shift).action_take()

    def test_takes_nothing_when_busy_or_off(self):
        free = self.published(None, "2030-01-07 08:00", "17:00")
        busy = self.shift(self.ann, "2030-01-07 16:00", "18:00")
        with self.assertRaisesRegex(UserError, "already have a shift"):
            self.as_ann(free).action_take()
        busy.unlink()
        leave = self.leave(self.ann, "2030-01-07 00:00", "2030-01-08 00:00")
        with self.assertRaisesRegex(UserError, "off then"):
            self.as_ann(free).action_take()
        leave.unlink()
        self.as_ann(free).action_take()

    def test_swap(self):
        shift = self.published(self.ann, "2030-01-07 08:00", "17:00")
        self.bob.pan_role_ids |= self.bar
        with self.assertRaises(UserError):
            self.as_ann(shift).action_ask_swap()
        self.company.pan_planning_change = "swap"
        self.as_ann(shift).action_ask_swap()
        self.assertEqual(shift.resource_id, self.ann, "hers until somebody takes it")
        with self.mails() as mails:
            self.seen(self.bob, shift).action_take()
        self.assertEqual((shift.resource_id, shift.swap_requested), (self.bob, False))
        self.assertEqual(
            [mail.email_to for mail in mails if mail.email_to], ["ann@example.com"]
        )

    def test_keep(self):
        self.company.pan_planning_change = "swap"
        shift = self.published(self.ann, "2030-01-07 08:00", "17:00")
        self.as_ann(shift).action_ask_swap()
        with self.assertRaises(UserError):
            self.seen(self.bob, shift).action_keep()
        self.as_ann(shift).action_keep()
        self.assertFalse(shift.swap_requested)

    def test_give_back(self):
        self.company.write(
            {"pan_planning_change": "give_back", "pan_planning_change_days": 3}
        )
        soon = self.published(self.ann, "2030-01-04 08:00", "17:00")
        later = self.published(self.ann, "2030-01-07 08:00", "17:00")
        with self.assertRaises(UserError):
            self.as_ann(soon).action_give_back()
        with (
            self.assertRaises(AccessError),
            mute_logger("odoo.addons.base.models.ir_rule"),
        ):
            self.seen(self.bob, later).action_give_back()
        self.as_ann(later).action_give_back()
        self.assertFalse(later.resource_id)
        self.assertEqual((later.state, later.role_id), ("published", self.bar))

    def told(self, act):
        """Who Odoo tells what, while something is done."""
        before = self.env["mail.notification"].search([])
        act()
        found = self.env["mail.notification"].search([]) - before
        return [(note.res_partner_id, note.mail_message_id.subject) for note in found]

    def test_the_planner_hears_of_it(self):
        self.company.pan_planning_change = "swap"
        shift = self.published(self.ann, "2030-01-07 08:00", "17:00")
        self.bob.pan_role_ids |= self.bar
        when = "the shift of Monday 7 January, 08:00 AM - 05:00 PM"
        planner = self.planner.partner_id
        self.assertEqual(
            self.told(self.as_ann(shift).action_ask_swap),
            [(planner, f"Ann asks to swap {when}")],
        )
        self.assertEqual(
            self.told(self.seen(self.bob, shift).action_take),
            [(planner, f"Bob took {when}")],
        )
        self.company.pan_planning_change = "give_back"
        self.assertEqual(
            self.told(self.seen(self.bob, shift).action_give_back),
            [(planner, f"Bob gave back {when}")],
        )

    def test_without_a_maker_the_one_who_published_hears_it_or_all_planners(self):
        self.company.pan_planning_change = "give_back"
        other = self.make_user("other", "pan_planning.group_planner")
        self.Shift = self.Shift.with_user(other)
        shift = self.shift(self.ann, "2030-01-07 08:00", "17:00")
        second = self.shift(self.ann, "2030-01-08 08:00", "17:00")
        shift.with_user(self.planner)._publish()
        other.active = False
        planner = self.planner.partner_id
        found = self.told(self.as_ann(shift).action_give_back)
        self.assertEqual([who for who, __ in found], [planner])
        self.env["pan.planning.sending"].search([]).unlink()
        second.write({"state": "published"})
        found = self.told(self.as_ann(second).action_give_back)
        self.assertIn(planner, [who for who, __ in found])

    def test_does_not_see_why_or_what_the_planner_wrote(self):
        shift = self.published(
            self.ann, "2030-01-07 08:00", "17:00", planner_note="Late twice"
        )
        self.leave(self.ann, "2030-01-07 00:00", "2030-01-08 00:00")
        Shift = self.env["pan.planning.shift"].with_user(self.ann.user_id)
        with (
            self.assertRaises(AccessError),
            mute_logger("odoo.addons.base.models.ir_model"),
        ):
            Shift.search([])
        with self.assertRaises(AccessError):
            self.as_ann(shift).read(["shift_id"])
        self.assertFalse(
            self.env["pan.planning.shift"].with_user(self.ann.user_id)._sees_conflicts()
        )
        self.assertFalse({"planner_note", "conflict"} & set(self.as_ann(shift)._fields))
        self.assertTrue(shift.is_on_leave)

    def test_the_planner_stays_in_the_company(self):
        other = self.env["res.company"].create({"name": "Other"})
        shift = self.env["pan.planning.shift"].create(
            {
                "company_id": other.id,
                "start": self.at("2030-01-07 08:00"),
                "stop": self.at("2030-01-07 17:00"),
            }
        )
        self.assertFalse(self.Shift.search([("id", "=", shift.id)]))
        with (
            self.assertRaises(AccessError),
            mute_logger("odoo.addons.base.models.ir_rule"),
        ):
            shift.with_user(self.planner).write({"note": "x"})

    def test_only_the_manager_sets_up(self):
        with (
            self.assertRaises(AccessError),
            mute_logger("odoo.addons.base.models.ir_model"),
        ):
            self.env["pan.planning.role"].with_user(self.planner).create(
                {"name": "Door"}
            )
        manager = self.make_user("manager", "pan_planning.group_manager")
        self.env["pan.planning.role"].with_user(manager).create({"name": "Door"})
        self.ann.with_user(manager).pan_role_ids = self.kitchen

    def test_a_portal_user_has_nothing(self):
        portal = new_test_user(self.env, "plan_portal", groups="base.group_portal")
        shift = self.published(None, "2030-01-07 08:00", "17:00")
        for name in (
            "action_take",
            "action_ask_swap",
            "action_keep",
            "action_give_back",
        ):
            with (
                self.assertRaises(AccessError),
                mute_logger("odoo.addons.base.models.ir_model"),
            ):
                getattr(self.seen(portal, shift), name)()
