# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError
from odoo.fields import Domain
from odoo.tests import Form, tagged
from odoo.tools.safe_eval import safe_eval

from .common import PlanningCase


@tagged("post_install", "-at_install")
class TestTemplate(PlanningCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Template = cls.env["pan.planning.template"]
        cls.Template.search([]).active = False
        cls.any, cls.at_bar, cls.at_kitchen = cls.Template.create(
            [
                {"start_time": 7, "end_time": 12},
                {"start_time": 9, "end_time": 17, "role_id": cls.bar.id},
                {"start_time": 22, "end_time": 6.5, "role_id": cls.kitchen.id},
            ]
        )
        cls.manager = cls.make_user("manager", "pan_planning.group_manager")

    def offered(self, **values):
        """The buttons on the form of a shift."""
        shift = self.Shift.new({"company_id": self.company.id, **values})
        names = {
            "company_id": shift.company_id.id,
            "template_role_ids": shift.template_role_ids.ids,
        }
        domain = safe_eval(shift._fields["template_id"].domain, names)
        return self.Template.search(Domain(domain))

    def test_only_the_templates_of_the_role(self):
        self.assertEqual(self.offered(), self.any | self.at_bar | self.at_kitchen)
        self.assertEqual(self.offered(role_id=self.bar.id), self.any | self.at_bar)
        self.assertEqual(
            self.offered(resource_id=self.bob.id), self.any | self.at_kitchen
        )
        self.bob.pan_role_ids |= self.bar
        self.assertEqual(
            self.offered(resource_id=self.bob.id),
            self.any | self.at_bar | self.at_kitchen,
        )
        self.bob.pan_role_ids = False
        self.assertEqual(len(self.offered(resource_id=self.bob.id)), 3)

    def test_employees_read_no_templates(self):
        with self.assertRaises(AccessError):
            self.Template.with_user(self.ann.user_id).search([])

    def save_as_template(self, shift):
        with Form(shift.with_user(self.manager)) as form:
            form.save_as_template = True
        return shift.template_id

    def test_save_as_template(self):
        for start, stop, name in (
            ("2030-01-07 08:15", "2030-01-07 17:00", "08:15 - 17:00 Bar"),
            ("2030-01-07 22:00", "2030-01-08 06:30", "22:00 - 06:30 Bar"),
            ("2030-01-07 16:00", "2030-01-08 00:00", "16:00 - 00:00 Bar"),
            ("2030-01-07 09:00", "2030-01-08 17:00", "09:00 - 17:00, 2 days Bar"),
            ("2030-01-07 22:00", "2030-01-09 06:00", "22:00 - 06:00, 3 days Bar"),
        ):
            with self.subTest(name):
                template = self.save_as_template(self.shift(self.ann, start, stop))
                self.assertEqual(template.name, name)
                day = self.at(start).date()
                times = [self.at(start), self.at(stop)]
                made = self.Shift.browse(
                    self.Shift.action_create_days(
                        {"template_id": template.id, "company_id": self.company.id},
                        [str(day)],
                    )
                )
                self.assertEqual([made.start, made.stop], times)

    def test_the_same_template_is_not_made_twice(self):
        before = self.Template.search_count([])
        shift = self.shift(self.ann, "2030-01-07 09:00", "17:00")
        self.assertEqual(self.save_as_template(shift), self.at_bar)
        # The change of the clock in between does not make it another one.
        shift = self.shift(self.ann, "2030-07-08 09:00", "17:00")
        self.assertEqual(self.save_as_template(shift), self.at_bar)
        self.assertEqual(self.Template.search_count([]), before)

    def test_a_new_shift_is_saved_as_template(self):
        shift = self.Shift.with_user(self.manager).create(
            {
                "resource_id": self.ann.id,
                "start": self.at("2030-01-07 10:00"),
                "stop": self.at("2030-01-07 14:00"),
                "save_as_template": True,
                "is_repeated": True,
                "repeat_type": "number",
                "repeat_number": 2,
            }
        )
        shifts = self.Shift.search([("repeat_id", "=", shift.repeat_id.id)])
        self.assertEqual(
            shifts.mapped("template_id.name"), ["10:00 - 14:00 Bar"], "every one of it"
        )
        self.assertFalse(any(shifts.mapped("repeat_changed")))

    def test_templates_are_of_the_manager(self):
        values = {
            "start": self.at("2030-01-07 10:00"),
            "stop": self.at("2030-01-07 14:00"),
            "company_id": self.company.id,
        }
        with self.assertRaises(AccessError):
            self.Shift.create({**values, "save_as_template": True})
        self.assertNotIn(
            "save_as_template", self.Shift.get_view(view_type="form")["arch"]
        )

    def test_saving_as_template_is_no_news(self):
        shift = self.published(self.ann, "2030-01-07 10:00", "14:00")
        self.save_as_template(shift)
        self.assertFalse(shift.to_resend)

    # ------------------------------------------------------------------------------------- several days at once

    def days(self, days, **values):
        ids = self.Shift.action_create_days(
            {"company_id": self.company.id, **values}, days
        )
        return self.Shift.browse(ids)

    def test_several_days_at_once(self):
        """Over the change of the clock on 31 March; a day that is there twice is one."""
        shifts = self.days(
            ["2030-04-01", "2030-03-29", "2030-03-29"],
            resource_id=self.bob.id,
            template_id=self.at_kitchen.id,
        )
        self.assertEqual(
            [(shift.start, shift.stop) for shift in shifts],
            [
                (self.at("2030-03-29 22:00"), self.at("2030-03-30 06:30")),
                (self.at("2030-04-01 22:00"), self.at("2030-04-02 06:30")),
            ],
        )
        self.assertEqual(shifts.role_id, self.kitchen)
        self.assertEqual(shifts.mapped("state"), ["draft"] * 2)

    def test_several_days_without_a_template(self):
        """The hours of the person; Saturday they have none."""
        ann = self.days(["2030-01-07", "2030-01-12"], resource_id=self.ann.id)
        self.assertEqual(
            [(shift.start, shift.stop) for shift in ann],
            [
                (self.at("2030-01-07 08:00"), self.at("2030-01-07 17:00")),
                (self.at("2030-01-12 09:00"), self.at("2030-01-12 17:00")),
            ],
        )
        free = self.days(["2030-01-07"], template_id=self.at_bar.id)
        self.assertEqual((free.role_id, free.resource_id.id), (self.bar, False))

    def test_several_days_by_the_clock_of_the_person(self):
        self.ann.tz = "America/New_York"
        shift = self.days(
            ["2030-01-07"], resource_id=self.ann.id, template_id=self.at_bar.id
        )
        self.assertEqual(shift.start, self.at("2030-01-07 09:00", "America/New_York"))
