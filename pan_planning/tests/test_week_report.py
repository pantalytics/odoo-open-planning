# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import PlanningCase


@tagged("post_install", "-at_install")
class TestWeekReport(PlanningCase):
    def print(self, user=None, scale="week", **context):
        action = (
            self.env["pan.planning.shift"]
            .with_user(user or self.planner)
            .with_context(
                pan_gantt_scale=scale,
                pan_gantt_first_day="2030-01-07",
                pan_gantt_start="2030-01-06 23:00:00",
                pan_gantt_stop="2030-01-13 23:00:00",
                **context,
            )
            .action_print_week()
        )
        self.assertEqual(action["type"], "ir.actions.report")
        return self.report(user or self.planner, action["data"])

    def report(self, user, data):
        report = self.env["report.pan_planning.report_week"].with_user(user)
        return report._get_report_values([], data)

    def rows(self, **kwargs):
        """``{name: {weekday: [(times, details, mark)]}}``, what is empty left out."""
        return {
            row["name"]: {
                number: [tuple(shift.values()) for shift in cell]
                for number, cell in enumerate(row["cells"])
                if cell
            }
            for row in self.print(**kwargs)["rows"]
        }

    def test_a_week(self):
        """A night belongs to the evening it starts, by the clock of the person, a longer shift to all its days."""
        self.published(self.ann, "2030-01-07 08:00", "17:00")
        self.shift(self.ann, "2030-01-07 18:00", "20:00")
        self.published(self.ann, "2030-01-13 22:00", "2030-01-14 06:00")
        self.published(self.ann, "2030-01-06 22:00", "2030-01-07 06:00")
        self.shift(self.bob, "2030-01-11 08:00", "2030-01-15 12:00")
        changed = self.published(self.bob, "2030-01-08 08:00", "12:00")
        changed.stop = self.at("2030-01-08 13:00")
        self.assertEqual(
            self.rows(),
            {
                "Ann": {
                    0: [
                        ("08:00 AM - 05:00 PM", "Bar", False),
                        ("06:00 PM - 08:00 PM", "Bar", "Draft"),
                    ],
                    6: [("10:00 PM - 06:00 AM", "Bar", False)],
                },
                "Bob": {
                    1: [("08:00 AM - 01:00 PM", "Kitchen", "Changed")],
                    4: [("08:00 AM →", "Kitchen", "Draft")],
                    5: [("→", "Kitchen", "Draft")],
                    6: [("→", "Kitchen", "Draft")],
                },
            },
        )

    def test_open_shifts_and_the_filter(self):
        self.shift(None, "2030-01-07 08:00", "17:00", role_id=self.bar.id)
        self.shift(self.bob, "2030-01-07 08:00", "17:00")
        self.assertEqual(list(self.rows()), ["Open Shifts", "Ann", "Bob"])
        only_bar = [("role_id", "=", self.bar.id)]
        self.assertEqual(
            list(self.rows(pan_gantt_domain=only_bar)), ["Open Shifts", "Ann"]
        )
        only_ann = [("resource_id", "=", self.ann.id)]
        self.assertEqual(
            list(self.rows(pan_gantt_domain=only_ann)), ["Open Shifts", "Ann"]
        )
        published = [("state", "=", "published")]
        self.assertEqual(self.rows(pan_gantt_domain=published), {"Ann": {}, "Bob": {}})

    def test_who_is_off_is_not_on_the_wall(self):
        self.leave(self.ann, "2030-01-08 00:00", "2030-01-09 00:00")
        html = self.render(self.planner)
        self.assertIn("Ann", html)
        self.assertNotIn("Time Off", html)

    def render(self, user, **context):
        data = {
            "first_day": "2030-01-07",
            "start": "2030-01-06 23:00:00",
            "stop": "2030-01-13 23:00:00",
            "domain": [],
        }
        report = self.env["ir.actions.report"].with_user(user).with_context(**context)
        html = report._render_qweb_html("pan_planning.report_week", [], data=data)[0]
        return html.decode()

    def test_no_query_per_person(self):
        def queries(count):
            people = self.env["resource.resource"].create(
                [
                    {
                        "name": f"P{count}-{number}",
                        "company_id": self.company.id,
                        "tz": "UTC",
                    }
                    for number in range(count)
                ]
            )
            for person in people:
                self.shift(person, "2030-01-07 08:00", "17:00", role_id=self.bar.id)
            self.env.flush_all()
            self.env.invalidate_all()
            before = self.env.cr.sql_log_count
            self.print()
            return self.env.cr.sql_log_count - before

        queries(1)
        few = queries(2)
        self.assertLessEqual(queries(30), few + 2)

    def test_in_the_language_of_the_reader(self):
        self.env["res.lang"]._activate_lang("nl_NL")
        self.shift(self.ann, "2030-01-07 08:00", "17:00")
        self.planner.lang = "nl_NL"
        html = self.render(self.planner, lang="nl_NL")
        self.assertIn("08:00 - 17:00", html)
        self.assertIn("ma 7 jan", html)

    def test_only_a_week_and_only_for_planners(self):
        with self.assertRaises(UserError):
            self.print(scale="month")
        with self.assertRaises(AccessError):
            self.print(user=self.ann.user_id)
        # Also when they ask for the report itself.
        with self.assertRaises(AccessError):
            self.report(self.ann.user_id, {})
