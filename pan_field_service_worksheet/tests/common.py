# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from contextlib import contextmanager

from odoo.addons.pan_field_service.tests.common import PNG
from odoo.addons.pan_field_service.tests.test_two_people import ClockCase

__all__ = ["PNG", "WorksheetCase"]


class WorksheetCase(ClockCase):
    """A template with a question of every type."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.template = cls.env["pan.fsm.worksheet.template"].create(
            {
                "name": "Boiler check",
                "question_ids": [
                    (0, 0, {"sequence": number, **question})
                    for number, question in enumerate(
                        [
                            {"name": "Before", "question_type": "heading"},
                            {
                                "name": "Valve closed",
                                "question_type": "check",
                                "required": True,
                                "help": "Turn it right",
                            },
                            {"name": "Serial number", "question_type": "text"},
                            {
                                "name": "Pressure",
                                "question_type": "number",
                                "required": True,
                                "unit": "bar",
                                "has_lowest": True,
                                "lowest": 1.5,
                                "has_highest": True,
                                "highest": 2.5,
                            },
                            {"name": "Next visit", "question_type": "date"},
                            {
                                "name": "Condition",
                                "question_type": "choice",
                                "option_ids": [
                                    (0, 0, {"name": "Good", "sequence": 1}),
                                    (0, 0, {"name": "Bad", "sequence": 2}),
                                ],
                            },
                            {"name": "After", "question_type": "heading"},
                            {"name": "Photo of the label", "question_type": "photo"},
                            {"name": "Remarks", "question_type": "long_text"},
                            {"name": "Tenant", "question_type": "signature"},
                        ]
                    )
                ],
            }
        )

    @contextmanager
    def refused_with(self, exception, words):
        """Odoo's assertRaisesRegex does not roll back what came before the error."""
        with self.assertRaises(exception) as said:
            yield
        self.assertRegex(str(said.exception), words)

    def worksheet(self, order=None, template=None, user=None):
        order = order or self.order(person=self.tech)
        worksheets = self.env["pan.fsm.worksheet"].with_user(user or self.env.user)
        return worksheets.create(
            {"order_id": order.id, "template_id": (template or self.template).id}
        )

    def answer(self, worksheet, name):
        answer = worksheet.answer_ids.filtered(
            lambda a: a.with_context(lang="en_US").name == name
        )
        self.assertEqual(len(answer), 1, name)
        return answer

    def fill(self, worksheet, **values):
        """Everything there is, or what is asked."""
        good = self.answer(worksheet, "Condition").choice_ids[0]
        for name, vals in {
            "Valve closed": {"value_check": "yes"},
            "Serial number": {"value_text": "SN 12"},
            "Pressure": {"value_number": 2.25},
            "Next visit": {"value_date": "2027-12-10"},
            "Condition": {"choice_id": good.id},
            "Photo of the label": {"photo": PNG},
            "Remarks": {"value_text": "Clean\nand dry"},
            "Tenant": {"signature": PNG, "signature_name": "Tom Tenant"},
        }.items():
            self.answer(worksheet, name).write(vals)

    def sign(self, order, user=None):
        order = order.with_user(user or self.tech_user)
        order.write({"signature": PNG, "signed_by": "Ada Lovelace"})
        return order
