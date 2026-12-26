# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields
from odoo.addons.pan_planning.tests.common import PlanningCase
from odoo.addons.pan_planning.tests.test_gantt import WEEK
from odoo.tests import new_test_user, tagged


@tagged("post_install", "-at_install")
class TestHolidays(PlanningCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.holiday = cls.env["hr.leave.type"].create(
            {
                "name": "Surgery",
                "requires_allocation": False,
                "leave_validation_type": "hr",
                "company_id": cls.company.id,
            }
        )

    def ask(self, day="2030-01-08"):
        leave = self.env["hr.leave"].create(
            {
                "employee_id": self.ann.employee_id.id,
                "holiday_status_id": self.holiday.id,
                "request_date_from": day,
                "request_date_to": day,
            }
        )
        self.assertEqual(leave.state, "confirm")
        return leave

    def row(self):
        """What the timeline of the week has for Ann, without the weekend."""
        self.env.invalidate_all()
        result = self.Shift.pan_gantt_load(
            [], ["resource_id"], "start", "stop", ["resource_id"], WEEK
        )
        info = result["info"][self.ann.id]
        whole = (self.at("2030-01-08 00:00"), self.at("2030-01-09 00:00"))
        away = [closed for closed in info["unavailable"] if closed[2]]
        for closed in away:
            # Asked from 8:00 to 17:00, drawn as the whole day.
            self.assertEqual(tuple(closed[:2]), whole)
        return info["capacity"], [(closed[2], closed[3:]) for closed in away]

    def test_asked_is_drawn_and_nothing_more(self):
        shift = self.shift(self.ann, "2030-01-08 08:00", "17:00")
        self.ask()
        self.assertEqual(self.row(), (40, [("Time Off Asked", (True,))]))
        self.assertFalse(shift.has_conflict)

    def test_approved_is_time_off(self):
        shift = self.shift(self.ann, "2030-01-08 08:00", "17:00")
        leave = self.ask()
        leave.action_approve()
        self.assertEqual(leave.state, "validate")
        self.assertEqual(self.row(), (32, [("Time Off", ())]))
        self.assertTrue(shift.is_on_leave)
        self.assertEqual(shift.conflict, "Time Off", "and not what for")

    def test_refused_is_nothing(self):
        leave = self.ask()
        leave.action_refuse()
        self.assertEqual(self.row(), (40, []))

    def test_working_elsewhere_is_not_away(self):
        self.holiday.time_type = "other"
        shift = self.shift(self.ann, "2030-01-08 08:00", "17:00")
        leave = self.ask()
        self.assertEqual(self.row(), (40, []))
        leave.action_approve()
        self.assertEqual(self.row(), (40, []))
        self.assertFalse(shift.has_conflict)

    def test_an_employee_does_not_see_it(self):
        self.company.pan_planning_open_all = True
        self.ask()
        result = self.seen(self.bob).pan_gantt_load(
            [], ["resource_id"], "start", "stop", ["resource_id"], WEEK
        )
        self.assertEqual(set(result["info"][self.ann.id]), {"image"})

    def test_what_is_asked_is_for_planners(self):
        """The timelines of other apps ask for the days off of a colleague too."""
        self.ask()
        colleague = new_test_user(self.env, "colleague_of_ann")
        week = [fields.Datetime.to_datetime(WEEK[name]) for name in ("start", "stop")]
        reasons = [
            {closed[2] for closed in info["unavailable"]}
            for user in (self.env.user, colleague)
            for info in self.ann.with_user(user)
            .sudo()
            ._pan_get_row_info(*week)
            .values()
        ]
        self.assertEqual(reasons, [{False, "Time Off Asked"}, {False}])
