# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime

from odoo.addons.pan_field_service_worksheet.models.importing import IMPORT
from odoo.exceptions import AccessError

from .common import PNG, WorksheetCase


class TestImport(WorksheetCase):
    def test_the_templates_after_the_orders(self):
        """No empty worksheets of today, and none that is asked again."""
        kind = self.env["fsm.order.type"].create({"name": "Imported"})
        order = self.order(type=kind.id)
        Template = self.env["pan.fsm.worksheet.template"].sudo()
        Template = Template.with_context(pan_worksheet_import=IMPORT)
        question = [(0, 0, {"name": "Dry"})]
        template = Template.create(
            {
                "name": "Imported",
                "question_ids": question,
                "order_type_ids": [(4, kind.id)],
            }
        )
        kind.sudo().with_context(
            pan_worksheet_import=IMPORT
        ).pan_worksheet_template_ids += Template.browse(self.template.id)
        self.assertFalse(order.pan_worksheet_ids)
        sheet = self.worksheet(order, template)
        template.question_ids = [(0, 0, {"name": "Clean"})]
        self.assertEqual(sheet.answer_ids.mapped("name"), ["Dry"])

    def test_from_another_system_with_its_own_moments(self):
        """As docs/WORKSHEETS.md tells it: on an order that is signed and done."""
        order = self.sign(self.order(person=self.tech)).sudo()
        order.pan_action_finish()
        Sheet = self.env["pan.fsm.worksheet"].sudo()
        sheet = Sheet.with_context(pan_worksheet_import=IMPORT).create(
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
        # Nothing of today on the order.
        self.assertFalse(
            order.message_ids.filtered(lambda m: "Boiler" in m.body or "Old" in m.body)
        )
        self.assertFalse(sheet.answer_ids.filtered("filled_on"))

    def test_nobody_switches_a_check_off_from_outside(self):
        """A context over RPC holds true, text and numbers."""
        kind = self.env["fsm.order.type"].create({"name": "Boiler"})
        kind.pan_worksheet_template_ids = self.template
        Orders = self.env["fsm.order"].with_user(self.planner)
        asked = Orders.with_context(pan_worksheet_import=True).create(
            {"location_id": self.location.id, "type": kind.id}
        )
        self.assertTrue(asked.pan_worksheet_ids)
        order = self.order(person=self.tech)
        for user in (self.planner, self.tech_user):
            for value in (True, "IMPORT", 1):
                Sheet = self.env["pan.fsm.worksheet"].with_user(user)
                Sheet = Sheet.with_context(pan_worksheet_import=value)
                sheet = Sheet.create(
                    {
                        "order_id": order.id,
                        "template_id": self.template.id,
                        "answer_ids": [(0, 0, {"name": "Mine"})],
                    }
                )
                self.assertEqual(len(sheet.answer_ids), len(self.template.question_ids))
                with self.refused_with(Exception, "Answer these questions first"):
                    self.sign(order.with_context(pan_worksheet_import=value), user)
                with self.assertRaises(AccessError):
                    sheet.answer_ids[1].write({"name": "Mine"})
