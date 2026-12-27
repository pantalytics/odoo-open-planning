# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import UserError
from odoo.fields import Datetime
from odoo.tests import Form, TransactionCase, new_test_user, tagged

DATES = ("date", "date_end")
MANAGER = "event.group_event_user"
# Tuesday 8 January in Amsterdam.
DAY = {
    "start": "2030-01-07 23:00:00",
    "stop": "2030-01-08 23:00:00",
    "first_day": "2030-01-08",
    "last_day": "2030-01-08",
    "scale": "day",
}


@tagged("post_install", "-at_install")
class TestEventTrackTimeline(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context={**cls.env.context, "tracking_disable": True})
        cls.event_user, cls.user = (
            new_test_user(cls.env, f"track_{name}", groups=groups)
            for name, groups in (("event", MANAGER), ("user", "base.group_user"))
        )
        cls.event = cls.env["event.event"].create(
            {
                "name": "Fair",
                "date_begin": "2030-01-08 07:00:00",
                "date_end": "2030-01-09 17:00:00",
                "date_tz": "Europe/Amsterdam",
            }
        )
        cls.hall, cls.attic = cls.env["event.track.location"].create(
            [{"name": "Hall"}, {"name": "Attic"}]
        )
        cls.talk = cls.env["event.track"].create(
            {
                "name": "Talk",
                "event_id": cls.event.id,
                "location_id": cls.hall.id,
                "date": "2030-01-08 09:00:00",
                "duration": 0.75,
            }
        )
        cls.here = [("event_id", "=", cls.event.id)]

    def load(self, user=None, group="location_id"):
        return (
            self.env["event.track"]
            .with_user(user or self.event_user)
            .pan_gantt_load(self.here, ["name", *DATES], *DATES, [group], DAY)
        )

    def test_every_location_has_a_row(self):
        result = self.load()
        self.assertEqual([each["id"] for each in result["records"]], self.talk.ids)
        rows = {row["id"] for row in result["rows"]}
        self.assertLessEqual({self.hall.id, self.attic.id}, rows)
        # Who only reads tracks has no right to the list of locations.
        result = self.load(self.user)
        self.assertEqual(len(result["records"]), 1)
        self.assertIsNone(result["rows"])

    def test_every_stage_has_a_row(self):
        stages = self.env["event.track.stage"].search([])
        rows = [row["id"] for row in self.load(group="stage_id")["rows"]]
        self.assertEqual(rows, stages.ids)

    def drag(self, vals, **seen):
        seen = {name: Datetime.to_string(self.talk[name]) for name in DATES} | seen
        self.talk.with_user(self.event_user).pan_gantt_write(vals, seen)
        self.env.flush_all()
        self.env.invalidate_all()

    def test_a_move_keeps_the_length(self):
        self.drag(
            {
                "date": "2030-01-08 13:00:00",
                "date_end": "2030-01-08 13:45:00",
                "location_id": self.attic.id,
            }
        )
        self.assertEqual(self.talk.duration, 0.75)
        self.assertEqual(Datetime.to_string(self.talk.date), "2030-01-08 13:00:00")
        self.assertEqual(Datetime.to_string(self.talk.date_end), "2030-01-08 13:45:00")
        self.assertEqual(self.talk.location_id, self.attic)

    def test_a_resize_changes_the_length(self):
        self.drag({"date_end": "2030-01-08 10:30:00"})
        self.assertEqual(self.talk.duration, 1.5)
        self.assertEqual(Datetime.to_string(self.talk.date), "2030-01-08 09:00:00")
        self.drag({"date": "2030-01-08 09:30:00"})
        self.assertEqual(Datetime.to_string(self.talk.date), "2030-01-08 09:30:00")
        self.assertEqual(Datetime.to_string(self.talk.date_end), "2030-01-08 10:30:00")
        self.assertEqual(self.talk.duration, 1)

    def test_an_old_screen(self):
        with self.assertRaises(UserError):
            self.drag({"date_end": "2030-01-08 10:30:00"}, date="2030-01-08 08:00:00")

    def test_a_new_one_has_the_length_of_the_spot(self):
        track = self.env["event.track"].with_context(
            default_event_id=self.event.id,
            default_date="2030-01-08 10:00:00",
            default_date_end="2030-01-08 12:00:00",
        )
        with Form(track) as form:
            form.name = "Workshop"
        track = form.record
        self.assertEqual(track.duration, 2)
        self.assertEqual(Datetime.to_string(track.date_end), "2030-01-08 12:00:00")

    def test_in_the_view_switcher(self):
        for name in ("action_event_track", "action_event_track_from_event"):
            action = self.env.ref(f"website_event_track.{name}")
            self.assertEqual(
                [mode for __, mode in action.views],
                [
                    "kanban",
                    "list",
                    "form",
                    "calendar",
                    "pan_gantt",
                    "graph",
                    "activity",
                ],
            )
            self.assertNotIn("pan_gantt", action.view_mode)

    def test_from_the_event_it_opens_on_its_first_day(self):
        arch = self.env["event.event"].get_view(view_type="form")["arch"]
        self.assertIn("{'initial_date': date_begin}", arch)
