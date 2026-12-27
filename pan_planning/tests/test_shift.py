# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import date, timedelta

from psycopg2 import IntegrityError

from odoo.exceptions import ValidationError
from odoo.tests import Form, tagged
from odoo.tools import mute_logger

from ..tools import to_local, to_utc
from .common import TZ, PlanningCase


@tagged("post_install", "-at_install")
class TestShift(PlanningCase):
    def test_hours_are_without_the_break(self):
        self.assertEqual(
            self.shift(self.ann, "2030-01-07 08:00", "17:00").allocated_hours, 8
        )
        self.assertEqual(
            self.shift(self.ann, "2030-01-07 08:00", "12:00").allocated_hours, 4
        )
        self.assertEqual(
            self.shift(None, "2030-01-07 08:00", "17:00").allocated_hours,
            8,
            "an open one too",
        )
        self.assertEqual(
            self.shift(
                self.ann, "2030-01-12 22:00", "2030-01-13 06:00"
            ).allocated_hours,
            8,
        )

    def test_hours_of_days_follow_the_calendar(self):
        shift = self.shift(self.ann, "2030-01-10 08:00", "2030-01-15 17:00")
        self.assertEqual(shift.allocated_hours, 32, "Thursday, Friday, Monday, Tuesday")

    def test_hours_and_percentage_go_together(self):
        shift = self.shift(
            self.ann, "2030-01-07 08:00", "17:00", allocated_percentage=50
        )
        self.assertEqual(shift.allocated_hours, 4)
        shift.allocated_hours = 6
        self.assertEqual(shift.allocated_percentage, 75)
        self.assertEqual(shift.allocated_hours, 6)
        shift.stop = self.at("2030-01-07 12:00")
        self.assertEqual(shift.allocated_hours, 3)

    def test_who_and_what_come_from_the_resource(self):
        department = self.env["hr.department"].create(
            {"name": "Floor", "company_id": self.company.id}
        )
        self.ann.employee_id.department_id = department
        shift = self.shift(self.ann, "2030-01-07 08:00", "17:00")
        self.assertEqual(shift.employee_id, self.ann.employee_id)
        self.assertEqual(shift.department_id, department)
        self.assertEqual(shift.user_id, self.ann.user_id)
        self.assertEqual(shift.role_id, self.bar)

    def test_a_role_stays_with_who_takes_over(self):
        """Dragged onto somebody without that role it is still the same work; without a role it gets theirs."""
        shift = self.shift(None, "2030-01-07 08:00", "17:00", role_id=self.kitchen.id)
        shift.pan_gantt_write({"resource_id": self.ann.id}, {"resource_id": False})
        self.assertEqual((shift.resource_id, shift.role_id), (self.ann, self.kitchen))
        plain = self.shift(None, "2030-01-08 08:00", "17:00")
        plain.resource_id = self.bob
        self.assertEqual(plain.role_id, self.kitchen)

    def test_another_person_on_a_new_form_brings_their_own_role(self):
        with Form(self.env["pan.planning.shift"]) as form:
            form.start = self.at("2030-01-07 08:00")
            form.stop = self.at("2030-01-07 17:00")
            form.resource_id = self.ann
            self.assertEqual(form.role_id, self.bar)
            form.resource_id = self.bob
            self.assertEqual(form.role_id, self.kitchen)
        with Form(form.record) as form:
            form.resource_id = self.ann
            self.assertEqual(form.role_id, self.kitchen, "saved: the same work")

    def test_a_machine_is_planned_too(self):
        machine = self.env["resource.resource"].create(
            {
                "name": "Lathe",
                "resource_type": "material",
                "company_id": self.company.id,
            }
        )
        shift = self.shift(machine, "2030-01-07 08:00", "17:00")
        self.assertFalse(shift.employee_id)
        self.assertEqual(shift.allocated_hours, 8)

    def test_refuses_what_cannot_be(self):
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"):
            self.shift(self.ann, "2030-01-07 17:00", "08:00")
        with self.assertRaises(ValidationError):
            self.shift(self.ann, "2030-01-07 08:00", "2031-01-07 17:00")
        shift = self.shift(self.ann, "2030-01-07 08:00", "17:00")
        for hours in (-1, 81):
            with self.assertRaisesRegex(ValidationError, "from 0 to 80 hours"):
                shift.allocated_hours = hours

    def test_a_resource_of_another_company(self):
        other = self.env["res.company"].create({"name": "Other"})
        stranger = self.env["resource.resource"].create(
            {"name": "Stranger", "company_id": other.id}
        )
        shift = self.shift(self.ann, "2030-01-07 08:00", "17:00")
        with self.assertRaises(ValidationError):
            shift.sudo().write(
                {"resource_id": stranger.id, "company_id": self.company.id}
            )

    def test_template(self):
        night = self.env["pan.planning.template"].create(
            {"start_time": 22, "end_time": 6.5, "role_id": self.kitchen.id}
        )
        self.assertEqual(night.name, "22:00 - 06:30 Kitchen")
        with Form(
            self.Shift.with_context(
                default_start="2030-01-07 08:00:00", default_stop="2030-01-07 16:00:00"
            )
        ) as form:
            form.resource_id = self.bob
            form.template_id = night
        shift = form.record
        self.assertEqual(to_local(shift.start, TZ).isoformat(), "2030-01-07T22:00:00")
        self.assertEqual(to_local(shift.stop, TZ).isoformat(), "2030-01-08T06:30:00")
        self.assertEqual(shift.role_id, self.kitchen)

    def test_a_template_is_found_by_what_it_is_called(self):
        """What somebody types in Template on a shift."""
        Template = self.env["pan.planning.template"].with_user(self.planner)
        night = self.env["pan.planning.template"].create(
            {"start_time": 22, "end_time": 6.5, "role_id": self.kitchen.id}
        )
        for typed in ("22:0", "kitchen", "22:00 - 06:30 Kitchen"):
            self.assertIn(night.id, dict(Template.name_search(typed)))
        self.assertNotIn(night.id, dict(Template.name_search("23:00")))
        self.assertIn(night, Template.search([("name", "ilike", "kitchen")]))
        self.assertNotIn(night, Template.search([("name", "not ilike", "kitchen")]))

    def test_a_new_shift_on_whole_days_gets_the_hours_of_the_person(self):
        context = {
            "default_resource_id": self.ann.id,
            "default_start": str(self.at("2030-01-07 09:00")),
            "default_stop": str(self.at("2030-01-07 17:00")),
        }
        names = ["resource_id", "start", "stop"]
        values = self.Shift.with_context(**context, pan_gantt_scale="week").default_get(
            names
        )
        self.assertEqual(to_local(values["start"], TZ).hour, 8, "Ann starts at eight")
        context["default_start"] = str(self.at("2030-01-07 06:00"))
        values = self.Shift.with_context(**context, pan_gantt_scale="day").default_get(
            names
        )
        self.assertEqual(
            str(values["start"]),
            str(self.at("2030-01-07 06:00")),
            "in a day the hour was chosen",
        )

    def test_who_leaves_gives_their_shifts_back(self):
        past = self.shift(self.ann, "2030-01-01 08:00", "17:00")
        coming = self.published(self.ann, "2030-01-07 08:00", "17:00")
        self.ann.employee_id.action_archive()
        self.assertFalse(self.ann.active)
        self.assertEqual(past.resource_id, self.ann)
        self.assertFalse(coming.resource_id)
        self.assertEqual(coming.state, "draft")

    def test_a_clock_that_jumps(self):
        zone = "Europe/Amsterdam"
        # 31 March 2030, 2:00 to 3:00 does not exist; 27 October 2030, it is there twice.
        skipped = to_utc(self.at("2030-03-31 02:30").replace(hour=2, minute=30), zone)
        self.assertEqual(to_local(skipped, zone).hour, 3)
        twice = to_utc(self.at("2030-10-27 02:30").replace(hour=2, minute=30), zone)
        self.assertEqual(to_local(twice, zone).hour, 2)
        self.assertEqual(
            to_utc(to_local(twice, zone) + timedelta(hours=1), zone) - twice,
            timedelta(hours=2),
        )

    def test_properties_of_the_role(self):
        self.bar.shift_properties_definition = [
            {"name": "door", "string": "Door", "type": "char"}
        ]
        shift = self.shift(
            self.ann,
            "2030-01-07 08:00",
            "17:00",
            role_id=self.bar.id,
            properties={"door": "Back"},
        )
        self.assertEqual(shift.properties["door"], "Back")
        copy = shift.copy()
        self.assertEqual(copy.properties["door"], "Back")
        next_week = self.Shift._copy_week(date(2030, 1, 14), [("id", "=", shift.id)])
        self.assertEqual(next_week.properties["door"], "Back")
        shift.write({"is_repeated": True, "repeat_type": "number", "repeat_number": 2})
        repeated = self.Shift.search([("repeat_id", "=", shift.repeat_id.id)])
        self.assertEqual(
            [each.properties["door"] for each in repeated], ["Back", "Back"]
        )

    def test_somebody_without_fixed_hours(self):
        """Flexible hours, or no calendar at all: a shift is as long as it is, at any time."""
        flexible = self.env["resource.calendar"].create(
            {
                "name": "Flexible",
                "schedule_type": "flexible",
                "hours_per_day": 6,
                "hours_per_week": 30,
                "tz": TZ,
            }
        )
        for calendar, hours, usual in (
            (flexible, 18, 15),
            (self.env["resource.calendar"], 24, 17),
        ):
            with self.subTest(calendar.name):
                person = self.make_person(
                    f"Flex {usual}", user=False, resource_calendar_id=calendar.id
                )
                evening = self.shift(person, "2030-01-07 20:00", "2030-01-08 01:00")
                sunday = self.shift(person, "2030-01-13 08:00", "17:00")
                long = self.shift(person, "2030-01-09 09:00", "2030-01-11 17:00")
                self.assertEqual(
                    [shift.allocated_hours for shift in (evening, sunday, long)],
                    [5, 9, hours],
                )
                self.assertFalse(any((evening | sunday).mapped("is_outside_hours")))
                self.assertFalse(evening.is_on_leave)
                values = self.Shift.with_context(
                    default_resource_id=person.id,
                    default_start=str(self.at("2030-01-14 09:00")),
                    default_stop=str(self.at("2030-01-14 17:00")),
                    pan_gantt_scale="week",
                ).default_get(["resource_id", "start", "stop"])
                self.assertEqual(
                    (values["start"], values["stop"]),
                    (self.at("2030-01-14 09:00"), self.at(f"2030-01-14 {usual}:00")),
                )
