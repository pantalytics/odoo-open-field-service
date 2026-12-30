# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime

from odoo import Command
from odoo.exceptions import AccessError, UserError

from .common import PNG, WorksheetCase


class TestSomebodyElse(WorksheetCase):
    """An old screen: what it sends says from which version of an answer it started."""

    def setUp(self):
        super().setUp()
        self.job = self.order(person=self.tech, person_ids=[(4, self.other.id)])
        self.sheet = self.worksheet(self.job)
        self.serial = self.answer(self.sheet, "Serial number")
        self.remarks = self.answer(self.sheet, "Remarks")

    def save(self, user, *answers, **vals):
        commands = [
            Command.update(answer.id, {**values, "version": version})
            for answer, version, values in answers
        ]
        vals["pan_worksheet_answer_ids"] = commands
        self.job.with_user(user).write(vals)

    def notes(self):
        return " ".join(self.job.message_ids.mapped("body"))

    def test_nothing_over_the_answer_of_another(self):
        gas = {"value_text": "Gas smell in the kitchen, valve shut"}
        self.save(self.tech_user, (self.remarks, 0, gas))
        self.save(
            self.other_user,
            (self.remarks, 0, {"value_text": "All fine"}),
            (self.serial, 0, {"value_text": "SN 1"}),
            resolution="Cleaned",
        )
        self.assertEqual(self.remarks.value_text, gas["value_text"])
        self.assertEqual(self.remarks.filled_by_id, self.tech_user)
        self.assertEqual(self.serial.value_text, "SN 1")
        self.assertIn("Cleaned", self.job.resolution)
        self.assertNotIn("Gas smell", self.notes())
        # Read, and changed on purpose.
        self.save(self.other_user, (self.remarks, 1, {"value_text": "All fine"}))
        self.assertEqual(self.remarks.value_text, "All fine")
        self.assertIn("Remarks: Gas smell in the kitchen, valve shut", self.notes())
        self.assertIn("All fine", self.notes())

    def test_ones_own_goes_on(self):
        """The answer of the first save got lost, and they typed on."""
        self.save(self.tech_user, (self.remarks, 0, {"value_text": "Half"}))
        self.save(self.tech_user, (self.remarks, 0, {"value_text": "Half a sentence"}))
        self.assertEqual(self.remarks.value_text, "Half a sentence")
        self.assertEqual(self.remarks.version, 2)
        self.assertNotIn("Half", self.notes())

    def test_over_rpc_it_is_refused(self):
        self.remarks.with_user(self.tech_user).value_text = "Mine"
        mine = self.remarks.with_user(self.other_user)
        with self.refused_with(UserError, "Tess|Tech"):
            mine.write({"value_text": "Yours", "version": 0})
        with self.assertRaises(AccessError):
            mine.write({"filled_by_id": self.other_user.id})

    def test_a_worksheet_that_was_removed(self):
        """The rest of what the technician typed is saved."""
        self.remarks.with_user(self.tech_user).value_text = "Dry"
        self.sheet.with_user(self.planner).unlink()
        self.assertIn("Worksheet: Boiler check", self.notes())
        self.assertIn("Remarks: Dry", self.notes())
        self.save(
            self.tech_user,
            (self.remarks, 1, {"value_text": "Very dry"}),
            resolution="Cleaned",
        )
        self.assertIn("Cleaned", self.job.resolution)

    def test_an_answer_of_another_order_is_refused(self):
        other = self.worksheet(self.order(person=self.other))
        remarks = self.answer(other, "Remarks")
        with self.assertRaises(AccessError):
            self.save(self.tech_user, (remarks, 0, {"value_text": "Mine"}))
        self.assertFalse(remarks.value_text)

    # What the customer has before them when they sign

    def sign_on(self, seen, *answers, user=None):
        self.save(
            user or self.tech_user,
            *answers,
            signature=PNG.decode(),
            signed_by="Ada",
            pan_worksheet_seen=seen,
        )

    def seen(self):
        return {str(a.id): a.version for a in self.job.pan_worksheet_answer_ids}

    def test_they_sign_for_what_is_on_the_screen(self):
        self.fill(self.sheet)
        old = self.seen()
        self.remarks.with_user(self.other_user).value_text = "Leaks"
        self.sign_on(old)
        self.assertFalse(self.job.signature)
        self.assertFalse(self.job.signed_on)
        self.assertEqual(self.job.signed_by, "Ada")
        self.sign_on(self.seen())
        self.assertTrue(self.job.signature)

    def test_a_worksheet_added_while_they_sign(self):
        self.fill(self.sheet)
        old = self.seen()
        self.worksheet(self.job, user=self.planner)
        self.sign_on(old, (self.serial, self.serial.version, {"value_text": "SN 5"}))
        self.assertFalse(self.job.signature)
        self.assertEqual(self.serial.value_text, "SN 5")
        self.assertEqual(self.job.signed_by, "Ada")
        # Not from a screen: refused, and it says why.
        with self.refused_with(UserError, "Boiler check 2: Valve closed, Pressure"):
            self.sign(self.job)

    def test_an_answer_that_was_not_taken_is_not_signed_for(self):
        """Also when the page closes: then the versions on the screen are not sent."""
        self.fill(self.sheet)
        version = self.remarks.version
        self.remarks.with_user(self.other_user).value_text = "Leaks"
        self.save(
            self.tech_user,
            (self.remarks, version - 1, {"value_text": "Dry"}),
            signature=PNG.decode(),
            signed_by="Ada",
        )
        self.assertFalse(self.job.signature)

    def test_changed_after_signing_is_on_the_report(self):
        with self.at("2026-12-10 08:00:00"):
            self.fill(self.sheet)
        with self.at("2026-12-10 09:00:00"):
            self.sign(self.job).pan_action_finish()
        html = self.env["ir.actions.report"]._render_qweb_html
        report = "pan_field_service.action_report_work_order"
        self.assertNotIn("Changed after", html(report, self.job.ids)[0].decode())
        with self.at("2026-12-12 09:00:00"):
            sheet = self.sheet.with_user(self.planner)
            self.answer(sheet, "Pressure").value_number = 2.4
            self.answer(sheet, "Next visit").value_date = False
            self.answer(sheet, "Photo of the label").photo = False
        page = html(report, self.job.ids)[0].decode()
        self.assertEqual(page.count("Changed after signing"), 3)
        self.assertIn("12/12/2026", page)
        self.assertEqual(self.sheet.answer_ids[3].filled_on, datetime(2026, 12, 12, 9))
