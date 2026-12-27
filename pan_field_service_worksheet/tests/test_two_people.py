# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import Command

from .common import WorksheetCase


class TestTwoPeople(WorksheetCase):
    """tools/worksheet_two_people.py does it at the same moment, in two transactions."""

    def test_each_their_own_question(self):
        order = self.order(person=self.tech, person_ids=[(4, self.other.id)])
        sheet = self.worksheet(order)
        serial = self.answer(sheet, "Serial number")
        remarks = self.answer(sheet, "Remarks")
        for user, answer, text in (
            (self.tech_user, serial, "SN 1"),
            (self.other_user, remarks, "Dry"),
        ):
            order.with_user(user).write(
                {
                    "pan_worksheet_answer_ids": [
                        Command.update(answer.id, {"value_text": text})
                    ]
                }
            )
        self.assertEqual((serial.value_text, remarks.value_text), ("SN 1", "Dry"))
