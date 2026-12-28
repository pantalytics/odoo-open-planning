# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.tests import HttpCase, tagged


@tagged("post_install", "-at_install")
class TestPanProjectTimelineJs(HttpCase):
    """The JavaScript tests of this module in a browser, as on a desk and as on a phone."""

    def run_hoot(self, preset):
        self.browser_js(
            f"/web/tests?headless&loglevel=2&preset={preset}&timeout=15000&filter=%22%40pan_project_timeline%22",
            "",
            "",
            login="admin",
            timeout=600,
            success_signal="[HOOT] Test suite succeeded",
        )

    def test_desktop(self):
        self.run_hoot("desktop")


@tagged("post_install", "-at_install")
class TestPanProjectTimelineJsPhone(TestPanProjectTimelineJs):
    browser_size = "375x667"
    touch_enabled = True

    def test_desktop(self):
        self.run_hoot("mobile")


@tagged("post_install", "-at_install")
class TestPanProjectTimelineScreen(HttpCase):
    def test_opens(self):
        """The code reaches the screen: the tests above load all of it at once, a user gets it in parts."""
        action = self.env["ir.actions.act_window"].create(
            {
                "name": "Tasks",
                "res_model": "project.task",
                "view_mode": "pan_gantt",
                "path": "pan-timeline-test",
            }
        )
        self.assertTrue(action)
        self.browser_js(
            "/odoo/pan-timeline-test",
            """
            const wait = setInterval(() => {
                if (document.querySelector(".o_pan_gantt_grid")) {
                    clearInterval(wait);
                    console.log("test successful");
                }
            }, 100);
            """,
            login="admin",
        )
