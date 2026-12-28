# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import date

from odoo.exceptions import UserError
from odoo.service.model import call_kw
from odoo.tests import tagged

from ..tools import to_local
from .common import TZ, PlanningCase


@tagged("post_install", "-at_install")
class TestCopyWeek(PlanningCase):
    def copy(self, first_day=date(2030, 1, 14), **kwargs):
        return self.Shift._copy_week(
            first_day, [("company_id", "=", self.company.id)], **kwargs
        )

    def test_same_day_same_time_as_draft(self):
        self.published(
            self.ann, "2030-01-07 08:00", "17:00", note="Keys", allocated_percentage=50
        )
        self.shift(None, "2030-01-13 22:00", "2030-01-14 06:00", role_id=self.bar.id)
        self.shift(self.ann, "2030-01-06 08:00", "17:00")
        self.shift(self.ann, "2030-01-14 07:00", "17:00")
        copies = self.copy()
        self.assertEqual(
            [
                to_local(moment, TZ).isoformat(" ", "minutes")
                for shift in copies
                for moment in (shift.start, shift.stop)
            ],
            [
                "2030-01-14 08:00",
                "2030-01-14 17:00",
                "2030-01-20 22:00",
                "2030-01-21 06:00",
            ],
        )
        self.assertEqual(copies.mapped("state"), ["draft", "draft"])
        self.assertEqual(
            (copies[0].resource_id, copies[0].note, copies[0].allocated_hours),
            (self.ann, "Keys", 4),
        )
        self.assertEqual(
            (copies[1].resource_id, copies[1].role_id),
            (self.env["resource.resource"], self.bar),
        )

    def test_twice_is_once(self):
        self.shift(self.ann, "2030-01-07 08:00", "17:00")
        first = self.copy()
        self.assertEqual(len(first), 1)
        self.assertFalse(self.copy())
        first.unlink()
        self.assertEqual(
            len(self.copy()), 1, "a copy that was deleted can be made again"
        )

    def test_what_is_there_already_without_a_mark(self):
        """A week that was copied in the Odoo these shifts came from: they do not say of what they are a copy."""
        for person in (self.ann, None, None):
            self.shift(person, "2030-01-07 08:00", "17:00", role_id=self.bar.id)
        there = [
            self.shift(person, "2030-01-14 08:00", "17:00", role_id=self.bar.id)
            for person in (self.ann, None)
        ]
        # Not the same: another role, other times, another person.
        self.shift(None, "2030-01-14 08:00", "17:00", role_id=self.kitchen.id)
        self.shift(self.ann, "2030-01-14 08:00", "16:00", role_id=self.bar.id)
        self.shift(self.bob, "2030-01-14 08:00", "17:00", role_id=self.bar.id)
        copies = self.copy()
        self.assertEqual(len(copies), 1, "two open shifts at once are two next week")
        self.assertFalse(copies.resource_id)
        self.assertFalse(self.copy())
        there[0].unlink()
        self.assertEqual(self.copy().resource_id, self.ann)

    def test_a_copy_that_is_known_stands_for_its_own_shift_only(self):
        """Two open shifts at once, copied one by one with a filter."""
        shifts = self.Shift
        for note in ("Front", "Back"):
            shifts |= self.shift(None, "2030-01-07 08:00", "17:00", note=note)
        monday = date(2030, 1, 14)
        for shift in shifts:
            copy = self.Shift._copy_week(monday, [("id", "=", shift.id)])
            self.assertEqual(copy.copied_from_id, shift)

    def test_over_the_clock_change(self):
        self.shift(self.ann, "2030-03-26 08:00", "17:00")
        copy = self.copy(date(2030, 4, 1))
        self.assertEqual(to_local(copy.start, TZ).isoformat(), "2030-04-02T08:00:00")

    def test_a_repeat_that_comes_by_itself_is_left_out(self):
        rule = {"is_repeated": True, "repeat_type": "number"}
        self.shift(self.ann, "2030-01-07 08:00", "17:00", repeat_number=2, **rule)
        ends = self.shift(
            self.bob, "2030-01-07 08:00", "17:00", repeat_number=1, **rule
        )
        copies = self.copy()
        self.assertEqual(copies.copied_from_id, ends)
        self.assertFalse(copies.repeat_id)

    def test_who_is_gone_becomes_an_open_shift(self):
        self.shift(self.ann, "2029-12-31 08:00", "17:00")
        self.ann.employee_id.action_archive()
        self.assertFalse(self.copy(date(2030, 1, 7)).resource_id)

    def test_button(self):
        self.shift(self.ann, "2030-01-07 08:00", "17:00")
        self.shift(self.bob, "2030-01-07 08:00", "17:00")
        context = {
            "pan_gantt_scale": "week",
            "pan_gantt_first_day": "2030-01-14",
            "pan_gantt_domain": [("resource_id", "=", self.ann.id)],
        }
        result = call_kw(
            self.Shift,
            "action_copy_previous_week",
            [[]],
            {"context": {**self.Shift.env.context, **context}},
        )
        self.assertEqual(result["params"]["message"], "1 shifts copied.")
        copy = self.Shift.search([("copied_from_id", "!=", False)])
        self.assertEqual(copy.resource_id, self.ann, "with its filter")
        self.assertEqual(
            result["params"]["next"]["infos"]["pan_gantt_highlight"], copy.ids
        )
        result = self.Shift.with_context(**context).action_copy_previous_week()
        self.assertEqual(result["params"]["message"], "Nothing to copy.")
        with self.assertRaises(UserError):
            self.Shift.with_context(
                **{**context, "pan_gantt_scale": "month"}
            ).action_copy_previous_week()

    def test_a_published_shift_is_split(self):
        """Hours by the calendar of each part, and the employee sees the whole until it is published again."""
        shift = self.published(
            self.ann,
            "2030-01-07 08:00",
            "2030-01-08 17:00",
            role_id=self.kitchen.id,
            note="Bring keys",
            allocated_percentage=50,
        )
        rest = shift._pan_gantt_split(
            {"stop": str(self.at("2030-01-07 17:00"))},
            {
                "start": str(self.at("2030-01-08 08:00")),
                "stop": str(self.at("2030-01-08 17:00")),
            },
        )
        self.assertEqual(
            [(part.state, part.to_resend) for part in (shift, rest)],
            [("published", True), ("draft", False)],
        )
        for part in (shift, rest):
            self.assertEqual((part.allocated_hours, part.allocated_percentage), (4, 50))
            self.assertEqual(
                (part.resource_id, part.role_id, part.note),
                (self.ann, self.kitchen, "Bring keys"),
            )
        seen = self.seen(self.ann).search([])
        self.assertEqual(seen.mapped("stop"), [self.at("2030-01-08 17:00")])
        (shift | rest)._publish()
        self.assertEqual(
            sorted(self.seen(self.ann).search([]).mapped("stop")),
            [self.at("2030-01-07 17:00"), self.at("2030-01-08 17:00")],
        )

    def test_a_shift_of_a_repeat_is_split(self):
        """Only this one, and the repeat goes on as it was."""
        shift = self.shift(
            self.ann,
            "2030-01-07 08:00",
            "17:00",
            is_repeated=True,
            repeat_type="number",
            repeat_number=3,
        )
        repeat = shift.repeat_id
        rest = shift._pan_gantt_split(
            {"stop": str(self.at("2030-01-07 12:00"))},
            {
                "start": str(self.at("2030-01-07 12:00")),
                "stop": str(self.at("2030-01-07 17:00")),
            },
        )
        self.assertFalse(rest.repeat_id)
        self.assertEqual((shift.repeat_id, shift.repeat_changed), (repeat, True))
        others = self.Shift.search([("repeat_id", "=", repeat.id)]) - shift
        self.assertEqual(others.mapped("allocated_hours"), [8, 8])
        self.assertFalse(any(others.mapped("repeat_changed")))

    def cut(self, shift, at):
        """Cut a shift at a moment on the wall."""
        moment = str(self.at(at))
        return shift._pan_gantt_split(
            {"stop": moment}, {"start": moment, "stop": str(shift.stop)}
        )

    def test_a_shift_split_after_it_was_copied(self):
        """The copy of the whole stands for both parts, and for a part of a part; once it is gone both come."""
        monday = date(2030, 1, 14)
        shift = self.shift(self.ann, "2030-01-07 08:00", "17:00")
        copy = self.Shift._copy_week(monday)
        rest = self.cut(shift, "2030-01-07 12:00")
        self.cut(rest, "2030-01-07 15:00")
        self.assertFalse(self.Shift._copy_week(monday), "double booked")
        self.assertEqual(len(self.Shift._copy_week(date(2030, 1, 21), weeks=2)), 3)
        copy.unlink()
        self.assertEqual(len(self.Shift._copy_week(monday)), 3)

    def test_a_shift_split_before_it_is_copied(self):
        monday = date(2030, 1, 14)
        self.cut(self.shift(self.ann, "2030-01-07 08:00", "17:00"), "2030-01-07 12:00")
        self.assertEqual(len(self.Shift._copy_week(monday)), 2)
        self.assertFalse(self.Shift._copy_week(monday))

    def test_a_question_to_swap_is_about_both_parts(self):
        self.company.pan_planning_change = "swap"
        shift = self.published(self.ann, "2030-01-07 08:00", "17:00")
        self.seen(self.ann, shift).action_ask_swap()
        rest = self.cut(shift, "2030-01-07 12:00")
        self.assertEqual((shift.swap_requested, rest.swap_requested), (True, True))
        (shift | rest)._publish()
        self.assertEqual((shift.swap_requested, rest.swap_requested), (True, True))
