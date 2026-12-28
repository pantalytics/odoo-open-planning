# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import Form, tagged

from ..tools import to_local
from .common import TZ, PlanningCase

WEEKLY = {"is_repeated": True, "repeat_unit": "week", "repeat_interval": 1}


@tagged("post_install", "-at_install")
class TestRepeat(PlanningCase):
    def repeat(self, start="2030-01-07 08:00", stop="17:00", resource=None, **rule):
        return self.shift(resource or self.ann, start, stop, **{**WEEKLY, **rule})

    def of(self, repeat):
        return self.Shift.search([("repeat_id", "=", repeat.id)], order="start")

    def walls(self, shifts, form="%m-%d %H:%M", field="start", tz=TZ):
        return [to_local(moment, tz).strftime(form) for moment in shifts.mapped(field)]

    def test_a_number_of_times(self):
        first = self.repeat(repeat_type="number", repeat_number=3)
        shifts = self.of(first.repeat_id)
        self.assertEqual(
            self.walls(shifts), ["01-07 08:00", "01-14 08:00", "01-21 08:00"]
        )
        self.assertEqual(shifts.mapped("state"), ["draft"] * 3)
        self.assertEqual(shifts.resource_id, self.ann)
        self.assertFalse(first.sudo().repeat_id.next_start)

    def test_until_a_day_that_counts(self):
        first = self.repeat(repeat_type="until", repeat_until="2030-01-21")
        self.assertEqual(len(self.of(first.repeat_id)), 3)
        with self.assertRaises(ValidationError):
            self.repeat(repeat_type="until", repeat_until="2030-01-01")
        with self.assertRaises(ValidationError):
            self.repeat(repeat_type="until")
        with self.assertRaises(ValidationError):
            self.repeat(repeat_type="number", repeat_number=0)

    def test_forever_is_as_far_as_the_company_plans(self):
        self.company.pan_planning_months_ahead = 1
        first = self.repeat()
        self.assertEqual(
            self.walls(self.of(first.repeat_id), "%m-%d"),
            ["01-07", "01-14", "01-21", "01-28"],
        )
        self.assertEqual(
            to_local(first.sudo().repeat_id.next_start, TZ).strftime("%m-%d"), "02-04"
        )

    def test_a_long_repeat_can_be_ended_and_changed(self):
        """Every day since years ago, as it comes from another Odoo: more than the 999 a person may choose."""
        self.company.pan_planning_months_ahead = 1
        for do in ("change", "delete"):
            with self.subTest(do):
                first = self.repeat(repeat_unit="day")
                repeat = first.sudo().repeat_id
                last = self.of(repeat)[-1]
                shifts = self.of(repeat)
                # The same days, counted from 1500 days earlier.
                repeat.write(
                    {
                        "first_start": self.at("2025-11-29 08:00"),
                        "first_stop": self.at("2025-11-29 17:00"),
                        "last_index": last.repeat_index + 1500,
                    }
                )
                for shift in shifts:
                    shift._write_shifts({"repeat_index": shift.repeat_index + 1500})
                changed = shifts[3].with_context(repeat_scope="later")
                if do == "change":
                    changed.write({"note": "New"})
                    self.assertEqual(self.of(changed.sudo().repeat_id)[0], shifts[3])
                else:
                    changed.unlink()
                self.assertEqual(
                    self.walls(self.of(repeat), "%m-%d"), ["01-07", "01-08", "01-09"]
                )
                self.assertFalse(repeat.next_start)
                self.assertIsNone(repeat._get_occurrence(1503))
                self.assertIsNotNone(repeat._get_occurrence(1502))

    def test_every_other_day_and_months_with_a_31st(self):
        days = self.repeat(
            repeat_unit="day", repeat_interval=2, repeat_type="number", repeat_number=3
        )
        self.assertEqual(
            self.walls(self.of(days.repeat_id), "%m-%d"), ["01-07", "01-09", "01-11"]
        )
        months = self.repeat(
            "2030-01-31 08:00",
            repeat_unit="month",
            repeat_type="number",
            repeat_number=4,
        )
        self.assertEqual(
            self.walls(self.of(months.repeat_id), "%m-%d"),
            ["01-31", "02-28", "03-31", "04-30"],
        )

    def test_the_clock_changes(self):
        """Summer time starts on 31 March 2030: 8:00 stays 8:00, and a night of 8 hours takes 7."""
        first = self.repeat("2030-03-25 08:00", repeat_type="number", repeat_number=2)
        shifts = self.of(first.repeat_id)
        self.assertEqual(self.walls(shifts), ["03-25 08:00", "04-01 08:00"])
        self.assertEqual([moment.hour for moment in shifts.mapped("start")], [7, 6])
        night = self.repeat(
            "2030-03-23 22:00",
            "2030-03-24 06:00",
            repeat_type="number",
            repeat_number=2,
        )
        nights = self.of(night.repeat_id)
        self.assertEqual(
            self.walls(nights, field="stop"), ["03-24 06:00", "03-31 06:00"]
        )
        self.assertEqual(
            [shift.stop - shift.start for shift in nights],
            [timedelta(hours=8), timedelta(hours=7)],
        )

    def test_the_clock_is_that_of_the_person(self):
        york = self.make_person("York")
        york.tz = "America/New_York"
        first = self.Shift.create(
            {
                "resource_id": york.id,
                "start": self.at("2030-03-04 08:00", york.tz),
                "stop": self.at("2030-03-04 16:00", york.tz),
                **WEEKLY,
                "repeat_type": "number",
                "repeat_number": 5,
            }
        )
        # New York changes on 10 March, Amsterdam three weeks later.
        shifts = self.of(first.repeat_id)
        self.assertEqual(self.walls(shifts, "%H:%M", tz=york.tz), ["08:00"] * 5)
        self.assertEqual(
            self.walls(shifts, "%H:%M"), ["14:00", "13:00", "13:00", "13:00", "14:00"]
        )

    def test_the_job_goes_on_where_it_was_and_never_twice(self):
        self.company.pan_planning_months_ahead = 1
        first = self.repeat()
        repeat = first.sudo().repeat_id
        self.of(repeat)[2].unlink()
        self.company.pan_planning_months_ahead = 2
        Repeat = self.env["pan.planning.repeat"]
        self.patch(
            type(self.env["ir.cron"]), "_commit_progress", lambda *args, **kwargs: 1
        )
        Repeat._cron_generate()
        expected = ["01-07", "01-14", "01-28", "02-04", "02-11", "02-18", "02-25"]
        self.assertEqual(
            self.walls(self.of(repeat), "%m-%d"),
            expected,
            "without the one that was deleted",
        )
        Repeat._cron_generate()
        self.assertEqual(self.walls(self.of(repeat), "%m-%d"), expected)

    def test_the_job_works_in_batches(self):
        self.company.pan_planning_months_ahead = 1
        repeat = self.repeat(repeat_unit="day").sudo().repeat_id
        self.company.pan_planning_months_ahead = 24
        before = len(self.of(repeat))
        self.assertFalse(repeat._generate(limit=200))
        self.assertEqual(len(self.of(repeat)), before + 200)
        self.patch(
            type(self.env["ir.cron"]), "_commit_progress", lambda *args, **kwargs: 1
        )
        self.env["pan.planning.repeat"]._cron_generate()
        self.assertGreater(repeat.next_start, repeat._get_horizon())
        self.assertEqual(len(self.of(repeat)), repeat.last_index + 1)

    def test_one_bad_repeat_does_not_stop_the_others(self):
        self.company.pan_planning_months_ahead = 1
        bad, good = (
            self.repeat().sudo().repeat_id,
            self.repeat(resource=self.bob).sudo().repeat_id,
        )
        self.company.pan_planning_months_ahead = 2
        self.patch(
            type(self.env["ir.cron"]), "_commit_progress", lambda *args, **kwargs: 1
        )
        generate = type(bad)._generate

        def fails_for_one(repeat, limit=None):
            if repeat == bad:
                raise ValueError("no")
            return generate(repeat, limit)

        self.patch(type(bad), "_generate", fails_for_one)
        with self.assertLogs("odoo.addons.pan_planning.models.repeat", "ERROR"):
            self.env["pan.planning.repeat"]._cron_generate()
        self.assertEqual((len(self.of(bad)), len(self.of(good))), (4, 8))

    def test_change_only_this(self):
        first = self.repeat(repeat_type="number", repeat_number=3)
        second = self.of(first.repeat_id)[1]
        second.write(
            {
                "start": self.at("2030-01-15 08:00"),
                "stop": self.at("2030-01-15 17:00"),
                "repeat_scope": "this",
            }
        )
        self.assertEqual(
            self.walls(self.of(first.repeat_id), "%m-%d"), ["01-07", "01-15", "01-21"]
        )
        self.assertTrue(second.repeat_changed)

    def test_change_this_and_later(self):
        first = self.repeat(repeat_type="number", repeat_number=5)
        shifts = self.of(first.repeat_id)
        shifts[3].write({"note": "Bring keys"})
        shifts[1].write(
            {
                "start": self.at("2030-01-15 10:00"),
                "stop": self.at("2030-01-15 19:00"),
                "resource_id": self.bob.id,
                "repeat_scope": "later",
            }
        )
        self.assertEqual(
            self.walls(shifts),
            ["01-07 08:00", "01-15 10:00", "01-22 10:00", "01-28 08:00", "02-05 10:00"],
        )
        self.assertEqual(shifts.mapped("resource_id.name"), ["Ann", "Bob"])
        self.assertEqual(
            shifts[3].resource_id, self.ann, "what was changed by itself stays"
        )
        old, new = first.sudo().repeat_id, shifts[1].sudo().repeat_id
        self.assertNotEqual(old, new)
        self.assertEqual((old.repeat_number, old.next_start), (1, False))
        self.assertEqual((new.repeat_number, len(self.of(new))), (4, 4))

    def test_change_the_first_and_later_keeps_one_repeat(self):
        first = self.repeat(repeat_type="number", repeat_number=3)
        old = first.sudo().repeat_id
        first.write({"note": "Hello", "repeat_scope": "later"})
        self.assertEqual(self.of(first.repeat_id).mapped("note"), ["Hello"] * 3)
        self.assertFalse(old.exists())

    def test_change_the_rule(self):
        first = self.repeat(repeat_type="number", repeat_number=4)
        second = self.of(first.repeat_id)[1]
        second.write({"repeat_interval": 2, "repeat_number": 2})
        self.assertEqual(self.walls(self.of(first.repeat_id), "%m-%d"), ["01-07"])
        self.assertEqual(
            self.walls(self.of(second.repeat_id), "%m-%d"), ["01-14", "01-28"]
        )

    def test_stop(self):
        first = self.repeat(repeat_type="number", repeat_number=4)
        second = self.of(first.repeat_id)[1]
        second.write({"is_repeated": False})
        self.assertFalse(second.repeat_id)
        self.assertEqual(self.of(first.repeat_id), first)

    def test_delete_this_and_later(self):
        first = self.repeat()
        shifts = self.of(first.repeat_id)
        shifts[1].unlink()
        shifts[2].with_context(repeat_scope="later").unlink()
        self.assertEqual(self.of(first.repeat_id), first)
        self.assertFalse(first.sudo().repeat_id.next_start)

    def test_who_is_gone_leaves_open_shifts(self):
        self.company.pan_planning_months_ahead = 1
        repeat = self.repeat().sudo().repeat_id
        self.ann.employee_id.action_archive()
        self.company.pan_planning_months_ahead = 2
        repeat._generate()
        self.assertFalse(self.of(repeat)[-1].resource_id)

    def test_who_is_gone_is_followed_up_for_the_whole_repeat(self):
        first = self.repeat(repeat_type="number", repeat_number=4)
        shifts = self.of(first.repeat_id)
        shifts[2].note = "Changed by itself"
        self.ann.employee_id.action_archive()
        self.assertFalse(shifts.resource_id)
        first.write({"resource_id": self.bob.id, "repeat_scope": "later"})
        self.assertEqual(
            [shift.resource_id for shift in shifts],
            [self.bob, self.bob, self.env["resource.resource"], self.bob],
        )

    def test_a_change_of_later_ones_keeps_the_day_of_the_month(self):
        self.company.pan_planning_months_ahead = 12
        first = self.repeat(
            "2030-01-31 08:00",
            repeat_unit="month",
            repeat_type="number",
            repeat_number=5,
        )
        shifts = self.of(first.repeat_id)
        shifts[1].write({"note": "Bring keys", "repeat_scope": "later"})
        shifts[2].write({"note": "No keys", "repeat_scope": "later"})
        self.assertEqual(
            self.walls(shifts, "%m-%d"), ["01-31", "02-28", "03-31", "04-30", "05-31"]
        )
        self.assertEqual(shifts[3].note, "No keys")
        shifts[3].write({"repeat_interval": 2, "repeat_number": 4})
        self.assertEqual(
            self.walls(self.of(shifts[3].repeat_id), "%m-%d"),
            ["04-30", "06-30", "08-31", "10-31"],
        )

    def test_a_change_of_later_ones_keeps_the_time_the_clock_skipped(self):
        """On 31 March 2030 there is no 2:30."""
        first = self.repeat(
            "2030-03-24 02:30", "06:00", repeat_type="number", repeat_number=3
        )
        shifts = self.of(first.repeat_id)
        expected = ["03-24 02:30", "03-31 03:30", "04-07 02:30"]
        self.assertEqual(self.walls(shifts), expected)
        shifts[1].write({"note": "Bring keys", "repeat_scope": "later"})
        self.assertEqual(self.walls(shifts), expected)

    def test_from_the_form(self):
        context = {
            "default_start": self.at("2030-01-07 08:00"),
            "default_stop": self.at("2030-01-07 17:00"),
        }
        with Form(self.Shift.with_context(**context)) as form:
            form.resource_id = self.ann
            form.is_repeated = True
            form.repeat_type = "number"
            form.repeat_number = 2
        self.assertEqual(len(self.of(form.record.repeat_id)), 2)
        with Form(form.record) as form:
            form.note = "Later too"
            form.repeat_scope = "later"
        self.assertEqual(
            self.of(form.record.repeat_id).mapped("note"), ["Later too"] * 2
        )

    def test_published_ones_are_marked(self):
        first = self.repeat(repeat_type="number", repeat_number=2)
        shifts = self.of(first.repeat_id)
        shifts._publish()
        first.write(
            {"start": first.start + timedelta(hours=1), "repeat_scope": "later"}
        )
        self.assertEqual(shifts.mapped("to_resend"), [True, True])
        self.assertEqual(fields.Datetime.now().year, 2030)
