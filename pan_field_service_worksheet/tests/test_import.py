# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime

from .common import PNG, WorksheetCase


class TestImport(WorksheetCase):
    def test_from_another_system_with_its_own_moments(self):
        """As docs/WORKSHEETS.md tells it: on an order that is signed and done."""
        order = self.sign(self.order(person=self.tech)).sudo()
        order.pan_action_finish()
        Sheet = self.env["pan.fsm.worksheet"].sudo()
        sheet = Sheet.with_context(pan_worksheet_import=True).create(
            {
                "order_id": order.id,
                "template_id": self.template.id,
                "name": "Boiler check",
                "answer_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Comments",
                            "question_type": "long_text",
                            "value_text": "Old",
                        },
                    ),
                    (
                        0,
                        0,
                        {
                            "name": "Tenant",
                            "question_type": "signature",
                            "signature": PNG,
                            "signature_name": "Tom",
                            "signature_on": "2024-02-03 10:00:00",
                        },
                    ),
                    (
                        0,
                        0,
                        {
                            "name": "Pressure",
                            "question_type": "number",
                            "value_number": 0,
                            "number_filled": True,
                        },
                    ),
                ],
            }
        )
        self.assertEqual(len(sheet.answer_ids), 3)
        self.assertEqual(sheet.progress, "3/3")
        signed = self.answer(sheet, "Tenant")
        self.assertEqual(signed.signature_on, datetime(2024, 2, 3, 10))
