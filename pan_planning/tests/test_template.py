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

    def test_another_template_takes_only_its_own_along(self):
        """The role of a template goes with it, that of the planner or the row stays."""
        self.ann.pan_role_ids |= self.kitchen
        with Form(self.Shift.with_context(default_start="2030-01-07 08:00:00")) as form:
            form.template_id = self.at_kitchen
            self.assertEqual(form.role_id, self.kitchen)
            form.template_id = self.any
            self.assertFalse(form.role_id)
            form.resource_id = self.ann
            self.assertEqual(form.role_id, self.bar)
            form.template_id = self.at_kitchen
            self.assertEqual(form.role_id, self.kitchen, "the person can do both")
            form.template_id = self.any
            self.assertEqual(form.role_id, self.bar, "their own again")
            form.role_id = self.kitchen
            form.template_id = self.at_bar
            self.assertEqual(form.role_id, self.kitchen, "the planner chose it")
        with Form(
            self.Shift.with_context(
                default_start="2030-01-07 08:00:00", default_role_id=self.bar.id
            )
        ) as form:
            form.template_id = self.any
            self.assertEqual(form.role_id, self.bar, "of the row")
            form.template_id = self.at_kitchen
            self.assertEqual(form.role_id, self.bar)

    def test_the_days_of_several_rows(self):
        """Everybody at the template, or at their own hours and role; one that cannot be leaves none."""
        days = ["2030-01-07", "2030-01-08"]
        rows = [[{"resource_id": person.id}, days] for person in (self.ann, self.bob)]
        shifts = self.Shift.browse(
            self.Shift.action_fill_rows(
                {"template_id": self.any.id, "role_id": False, "note": "Fair"}, rows
            )
        )
        self.assertEqual(
            [(shift.resource_id, shift.role_id, shift.start) for shift in shifts],
            [
                (person, role, self.at(f"{day} 07:00"))
                for person, role in ((self.ann, self.bar), (self.bob, self.kitchen))
                for day in days
            ],
        )
        self.assertEqual(set(shifts.mapped("note")), {"Fair"})
        # On the row of a role, and on that of nobody whoever the form still held.
        ids = self.Shift.action_fill_rows(
            {"resource_id": self.ann.id}, [[{"role_id": self.kitchen.id}, days]]
        )
        self.assertEqual(self.Shift.browse(ids).role_id, self.kitchen)
        ids = self.Shift.action_fill_rows(
            {"resource_id": self.ann.id}, [[{"resource_id": False}, days]]
        )
        self.assertFalse(self.Shift.browse(ids).resource_id)

    def drag(self, start, stop, **values):
        return Form(
            self.Shift.with_context(
                default_start=str(self.at(start)),
                default_stop=str(self.at(stop)),
                **values,
            )
        )

    def test_a_template_on_a_drag_of_several_days(self):
        """A shift on every day, by the clock on the wall: the clock changes on 31 March."""
        form = self.drag("2030-03-29 09:00", "2030-04-02 17:00")
        form.resource_id = self.bob
        self.assertFalse(form.fill_until)
        form.template_id = self.any
        self.assertEqual(str(form.fill_until), "2030-04-02")
        form.template_id = self.at_kitchen
        self.assertEqual(str(form.fill_until), "2030-04-02", "also after another one")
        form.save()
        shifts = self.Shift.search([("resource_id", "=", self.bob.id)], order="start")
        days = ["2030-03-29", "2030-03-30", "2030-03-31", "2030-04-01", "2030-04-02"]
        self.assertEqual(
            shifts.mapped("start"), [self.at(f"{day} 22:00") for day in days]
        )
        self.assertEqual(shifts[1].stop, self.at("2030-03-31 06:30"))
        self.assertEqual(shifts.template_id, self.at_kitchen)

    def test_one_shift_where_one_is_meant(self):
        """Without a template, with one of more days, on one day, or with the field emptied."""
        long = self.Template.create(
            {"start_time": 9, "end_time": 17, "duration_days": 3}
        )
        for stop, template, empty in (
            ("2030-01-11 17:00", self.Template, False),
            ("2030-01-11 17:00", long, False),
            ("2030-01-07 17:00", self.any, False),
            ("2030-01-08 06:00", self.any, False),
            ("2030-01-11 17:00", self.any, True),
        ):
            with self.subTest(stop=stop, template=template.name):
                before = self.Shift.search_count([])
                form = self.drag("2030-01-07 09:00", stop)
                form.template_id = template
                if empty:
                    form.fill_until = False
                self.assertFalse(form.fill_until)
                form.save()
                self.assertEqual(self.Shift.search_count([]), before + 1)
        # One that is there already stays one.
        shift = self.shift(self.ann, "2030-01-07 09:00", "2030-01-11 17:00")
        before = self.Shift.search_count([])
        with Form(shift) as form:
            form.template_id = self.any
            self.assertFalse(form.fill_until)
        self.assertEqual(self.Shift.search_count([]), before)
