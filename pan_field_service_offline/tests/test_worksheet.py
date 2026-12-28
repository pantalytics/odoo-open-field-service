# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging

from odoo.tests import tagged

from .common import PNG, OfflineCase, Phone, ms

_logger = logging.getLogger(__name__)


@tagged("post_install", "-at_install")
class TestWorksheet(OfflineCase):
    """The worksheets of pan_field_service_worksheet, when they are there."""

    def setUp(self):
        super().setUp()
        self.job = self.order(person=self.tech)
        self.there = "pan.fsm.worksheet" in self.env
        _logger.info(
            "pan_field_service branch: offline_worksheet %s",
            "on" if self.there else "off",
        )
        if not self.there:
            return
        template = self.env["pan.fsm.worksheet.template"].create(
            {
                "name": "Boiler check",
                "question_ids": [
                    (
                        0,
                        0,
                        {"name": "Valve", "question_type": "check", "required": True},
                    ),
                    (0, 0, {"name": "Pressure", "question_type": "number"}),
                    (0, 0, {"name": "Remarks", "question_type": "text"}),
                    (0, 0, {"name": "Next", "question_type": "date"}),
                    (0, 0, {"name": "Label", "question_type": "photo"}),
                    (0, 0, {"name": "Tenant", "question_type": "signature"}),
                    (
                        0,
                        0,
                        {
                            "name": "Condition",
                            "question_type": "choice",
                            "option_ids": [
                                (0, 0, {"name": "Good"}),
                                (0, 0, {"name": "Bad"}),
                            ],
                        },
                    ),
                ],
            }
        )
        self.sheet = self.env["pan.fsm.worksheet"].create(
            {"order_id": self.job.id, "template_id": template.id}
        )

    def shown(self, phone, name):
        [sheet] = phone.shown["worksheets"]
        return next(a for a in sheet["answers"] if a["name"] == name)

    def answer(self, phone, name, **values):
        shown = self.shown(phone, name)
        data = {"answer": shown["id"], "version": shown["version"], "values": values}
        return phone.action("answer", **data)

    def test_every_type(self):
        phone = Phone(self, self.job)
        if not self.there:
            self.assertEqual(phone.shown["worksheets"], [])
            answer = phone.send(
                "answer", answer=1, version=1, values={"value_text": "x"}
            )
            self.refused(answer, "cannot read")
            return
        self.refused(phone.send("sign", signature=PNG, name="Ada"), "Valve")
        good = self.shown(phone, "Condition")["options"][0]["id"]
        for name, values in {
            "Valve": {"value_check": "yes"},
            "Pressure": {"value_number": 1.5, "number_filled": True},
            "Remarks": {"value_text": "Fine"},
            "Next": {"value_date": "2027-12-10"},
            "Label": {"photo": PNG},
            "Tenant": {"signature": PNG, "signature_name": "Bea"},
            "Condition": {"choice_id": good},
        }.items():
            action = self.answer(phone, name, **values)
            self.assertEqual(phone.take(action), {"done": True}, name)
            self.assertEqual(phone.take(action), {"done": True}, name)
        phone.does("sign", signature=PNG, name="Ada")
        phone.does("finish")
        self.assertTrue(self.job.is_closed)
        phone.read()
        self.assertEqual(self.shown(phone, "Pressure")["value_number"], 1.5)
        self.assertEqual(self.shown(phone, "Condition")["choice_id"], good)
        self.assertTrue(self.shown(phone, "Label")["photo"])

    def test_signed_later_than_it_was_filled_in(self):
        """All of it comes in at once: filled in before the signature all the same."""
        if not self.there:
            return
        with self.at("2026-12-10 08:00:00"):
            phone = Phone(self, self.job)
        filled = self.answer(phone, "Valve", value_check="yes")
        filled.update(at=ms(self.clock(9)), sent=ms(self.clock(12)))
        with self.at("2026-12-10 12:00:00"):
            self.assertEqual(phone.take(filled), {"done": True})
            phone.does("sign", at=self.clock(9, 30), signature=PNG, name="Ada")
        answer = self.sheet.answer_ids[0]
        self.assertEqual(answer.filled_on, self.clock(9))
        self.assertLess(answer.filled_on, self.job.signed_on)

    def test_no_answers(self):
        if not self.there:
            return
        phone = Phone(self, self.job)
        for name, values in (
            ("Valve", {"value_check": "maybe"}),
            ("Valve", {"question_type": "text"}),
            ("Valve", {"order_id": 5}),
            ("Valve", {}),
            ("Pressure", {"value_number": "5"}),
            ("Pressure", {"value_number": float("nan")}),
            ("Next", {"value_date": "tomorrow"}),
            ("Next", {"value_date": 5}),
            ("Condition", {"choice_id": "1"}),
            ("Label", {"photo": "no photo"}),
        ):
            answer = phone.take(self.answer(phone, name, **values))
            self.assertTrue(answer.get("refused"), values)
        # A question of another order.
        other = self.order(person=self.other)
        sheet = self.env["pan.fsm.worksheet"].create(
            {"order_id": other.id, "template_id": self.sheet.template_id.id}
        )
        data = {"version": 0, "values": {"value_check": "yes"}}
        answer = phone.send("answer", answer=sheet.answer_ids[0].id, **data)
        self.refused(answer, "removed")
        self.assertFalse(sheet.answer_ids[0].value_check)

    def test_somebody_else_answered(self):
        if not self.there:
            return
        phone = Phone(self, self.job)
        remarks = self.sheet.answer_ids.filtered(lambda a: a.name == "Remarks")
        remarks.with_user(self.planner).write({"value_text": "Of the office"})
        action = self.answer(phone, "Remarks", value_text="Mine")
        answer = phone.take(action)
        self.assertEqual(answer["theirs"]["text"], "Of the office")
        self.assertEqual(remarks.value_text, "Of the office")
        action["data"]["version"] = answer["theirs"]["version"]
        self.assertEqual(phone.take(action), {"done": True})
        self.assertEqual(remarks.value_text, "Mine")
        check = self.answer(phone, "Valve", value_check="yes")
        self.assertEqual(phone.take(check), {"done": True})
        # They answered it after seeing the other one; the rest is as it was.
        self.assertTrue(phone.send("sign", signature=PNG, name="Ada"))

    def test_a_question_that_depends_on_another(self):
        """The phone has what it needs to decide, and the server decides itself."""
        if not self.there:
            return
        template = self.env["pan.fsm.worksheet.template"].create(
            {
                "name": "Leak check",
                "question_ids": [
                    (0, 0, {"key": "leak", "name": "Leak"}),
                    (
                        0,
                        0,
                        {
                            "name": "Where",
                            "question_type": "text",
                            "required": True,
                            "condition_key": "leak",
                            "condition_values": ["yes"],
                        },
                    ),
                ],
            }
        )
        job = self.order(person=self.tech)
        self.env["pan.fsm.worksheet"].create(
            {"order_id": job.id, "template_id": template.id}
        )
        phone = Phone(self, job)
        where = self.shown(phone, "Where")
        self.assertEqual(where["condition_key"], self.shown(phone, "Leak")["key"])
        self.assertEqual(where["condition_values"], ["yes"])
        self.assertTrue(
            phone.take(self.answer(phone, "Leak", value_check="yes"))["done"]
        )
        self.refused(phone.send("sign", signature=PNG, name="Ada"), "Where")
        # In the order they were typed, the last one hides the one before it.
        self.assertTrue(
            phone.take(self.answer(phone, "Where", value_text="Sink"))["done"]
        )
        self.assertTrue(
            phone.take(self.answer(phone, "Leak", value_check="no"))["done"]
        )
        phone.does("sign", signature=PNG, name="Ada")
        phone.does("finish")
        self.assertTrue(job.is_closed)
        self.assertEqual(job.pan_worksheet_ids.answer_ids[1].value_text, "Sink")
