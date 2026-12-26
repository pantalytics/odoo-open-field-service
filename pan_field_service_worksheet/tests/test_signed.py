# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import Command
from odoo.exceptions import UserError

from .common import PNG, WorksheetCase


class TestSigned(WorksheetCase):
    """What the customer signed is what was on the worksheets at that moment."""

    def setUp(self):
        super().setUp()
        self.job = self.order(person=self.tech)
        self.sheet = self.worksheet(self.job, user=self.tech_user)
        self.fill(self.sheet)

    def attempts(self, user):
        order = self.job.with_user(user)
        sheet = self.sheet.with_user(user)
        serial = self.answer(sheet, "Serial number")
        photo = self.answer(sheet, "Photo of the label")
        Files = self.env["ir.attachment"].with_user(user)
        kept = self.env["ir.attachment"].search(
            [
                ("res_model", "=", photo._name),
                ("res_id", "=", photo.id),
                ("res_field", "=", "photo"),
            ]
        )
        self.assertEqual(len(kept), 1)
        on_photo = {"name": "x", "res_model": photo._name, "res_id": photo.id}
        return {
            "write an answer": lambda: serial.write({"value_text": "Other"}),
            "take a photo away": lambda: photo.write({"photo": False}),
            "write through the order": lambda: order.write(
                {
                    "pan_worksheet_answer_ids": [
                        Command.update(serial.id, {"value_text": "Other"})
                    ]
                }
            ),
            "add a worksheet": lambda: self.worksheet(self.job, user=user),
            "add one through the order": lambda: order.write(
                {
                    "pan_worksheet_ids": [
                        Command.create({"template_id": self.template.id})
                    ]
                }
            ),
            "remove a worksheet": sheet.unlink,
            "press Remove": sheet.pan_action_remove,
            "ask for a worksheet": order.pan_action_add_worksheet,
            "another file": lambda: Files.create({**on_photo, "raw": b"x"}),
            "write the file": lambda: kept.with_user(user).write({"raw": b"x"}),
            "delete the file": kept.with_user(user).unlink,
        }

    def refused(self, user):
        for name, attempt in self.attempts(user).items():
            with (
                self.subTest(attempt=name, user=user.login),
                self.assertRaises(UserError),
            ):
                attempt()
        self.assertEqual(self.answer(self.sheet, "Serial number").answer, "SN 12")
        self.assertTrue(self.answer(self.sheet, "Photo of the label").photo)

    def test_nobody_changes_it_under_the_signature(self):
        self.sign(self.job)
        for user in (self.tech_user, self.planner):
            self.refused(user)
            with self.refused_with(UserError, "The customer signed"):
                self.attempts(user)["write an answer"]()

    def test_a_done_order_is_the_offices_to_correct(self):
        self.sign(self.job).pan_action_finish()
        self.refused(self.tech_user)
        sheet = self.sheet.with_user(self.planner)
        self.answer(sheet, "Pressure").value_number = 3
        self.answer(sheet, "Photo of the label").photo = False
        noted = " ".join(self.job.message_ids.mapped("body"))
        self.assertIn("Pressure: 2.25 bar → 3 bar", noted)
        self.assertIn("Photo of the label: Photo → nothing", noted)
        sheet.unlink()
        noted = " ".join(self.job.message_ids.mapped("body"))
        self.assertIn("Worksheet: Boiler check → nothing", noted)

    def test_a_photo_past_the_answer(self):
        """As a file it would be on the report without a word."""
        photo = self.answer(self.sheet, "Photo of the label")
        self.sign(self.job).pan_action_finish()
        on_photo = {"res_model": photo._name, "res_id": photo.id, "res_field": "photo"}
        for user in (self.planner, self.tech_user):
            Files = self.env["ir.attachment"].with_user(user)
            with self.assertRaises(UserError):
                Files.create({"name": "photo", "datas": PNG, **on_photo})
        photo.with_user(self.planner).photo = False
        with self.at("2030-01-01 10:00:00"):
            photo.with_user(self.planner).photo = PNG
        self.assertTrue(photo._pan_is_corrected())

    def test_a_cancelled_order(self):
        sheet = self.worksheet(order := self.order(person=self.tech))
        order.action_cancel()
        with self.refused_with(UserError, "is closed. Ask the office"):
            self.answer(sheet.with_user(self.tech_user), "Remarks").value_text = "Late"
        self.answer(sheet.with_user(self.planner), "Remarks").value_text = "Too late"

    def test_the_same_again_under_the_signature(self):
        """The phone did not hear that it was saved."""
        serial = self.answer(self.sheet, "Serial number")
        pressure = self.answer(self.sheet, "Pressure")
        vals = {
            "pan_worksheet_answer_ids": [
                Command.update(serial.id, {"value_text": "SN 99"}),
                Command.update(
                    pressure.id, {"value_number": 2.4, "number_filled": True}
                ),
            ],
            "signature": PNG.decode(),
            "signed_by": "Ada Lovelace",
        }
        mine = self.as_tech(self.job)
        mine.write(vals)
        signed_on = mine.signed_on
        mine.write(vals)
        self.assertEqual(serial.value_text, "SN 99")
        self.assertEqual(mine.signed_on, signed_on)
        vals["pan_worksheet_answer_ids"][0][2]["value_text"] = "SN 100"
        with self.refused_with(UserError, "The customer signed"):
            mine.write(vals)
