# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.tests import HttpCase, tagged


@tagged("post_install", "-at_install")
class TestFieldServiceTimelineJs(HttpCase):
    """The JavaScript tests of this module in a browser, as on a desk and as on a phone."""

    def run_hoot(self, preset):
        self.browser_js(
            f"/web/tests?headless&loglevel=2&preset={preset}&timeout=15000&filter=%22%40pan_field_service_timeline%22",
            "",
            "",
            login="admin",
            timeout=600,
            success_signal="[HOOT] Test suite succeeded",
        )

    def test_desktop(self):
        self.run_hoot("desktop")


@tagged("post_install", "-at_install")
class TestFieldServiceTimelineJsPhone(TestFieldServiceTimelineJs):
    browser_size = "375x667"
    touch_enabled = True

    def test_desktop(self):
        self.run_hoot("mobile")
