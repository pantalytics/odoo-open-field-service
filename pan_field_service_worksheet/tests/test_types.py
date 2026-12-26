# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError, UserError

from .common import WorksheetCase


class TestTypes(WorksheetCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Type = cls.env["fsm.order.type"]
        cls.boiler = Type.create({"name": "Boiler"})
        cls.boiler.pan_worksheet_template_ids = cls.template
        cls.other_type = Type.create({"name": "Other"})
        cls.leak = cls.env["pan.fsm.worksheet.template"].create(
            {"name": "Leak", "question_ids": [(0, 0, {"name": "Dry"})]}
        )

    def templates(self, order):
        return order.pan_worksheet_ids.template_id

    def test_a_technician_does_not_change_the_type(self):
        """Required questions went with it, and came back as their own."""
        order = self.order(person=self.tech, type=self.boiler.id)
        sheet = order.pan_worksheet_ids
        mine = self.as_tech(order)
        for kind in (self.other_type.id, False):
            with self.refused_with(AccessError, "Ask the office"):
                mine.write({"type": kind})
        mine.write({"type": self.boiler.id, "resolution": "Same type"})
        self.assertEqual(order.pan_worksheet_ids, sheet)
        order.with_user(self.planner).type = self.other_type
        self.assertFalse(order.pan_worksheet_ids)

    def test_what_the_type_asks_is_of_the_office(self):
        """Also when the technician made the order."""
        order = self.order(person=self.tech, type=self.boiler.id)
        sheet = order.pan_worksheet_ids
        self.env.cr.execute(
            "UPDATE pan_fsm_worksheet SET create_uid = %s WHERE id = %s",
            [self.tech_user.id, sheet.id],
        )
        sheet.invalidate_recordset()
        self.assertTrue(sheet.of_office)
        with self.assertRaises(AccessError):
            sheet.with_user(self.tech_user).unlink()

    def test_planned_orders_get_it_too(self):
        planned, started, signed, done, removed = (
            self.order(person=self.tech, type=self.boiler.id) for _n in range(5)
        )
        started.pan_started_at = "2026-12-01 08:00:00"
        for order in (signed, done):
            self.fill(order.pan_worksheet_ids)
            self.sign(order)
        self.as_tech(done).pan_action_finish()
        sent = []
        self.patch(
            type(self.env["res.users"]),
            "_bus_send",
            lambda user, kind, message, **more: sent.append(message),
        )
        self.boiler.pan_worksheet_template_ids += self.leak
        both = self.template | self.leak
        self.assertEqual(self.templates(planned), both)
        for order in (started, signed, done):
            self.assertEqual(self.templates(order), self.template)
        self.assertEqual(sent[-1]["message"], "Added to 2 open work orders.")
        # Off the type: what is planned stays as it is.
        self.boiler.pan_worksheet_template_ids -= self.leak
        self.assertEqual(self.templates(removed), both)

    def test_from_the_template(self):
        """Its types, its first question and out of the archive."""
        order = self.order(type=self.other_type.id)
        new = self.env["pan.fsm.worksheet.template"].create(
            {"name": "New", "order_type_ids": [(4, self.other_type.id)]}
        )
        self.assertFalse(self.templates(order))
        new.question_ids = [(0, 0, {"name": "Dry"})]
        self.assertEqual(self.templates(order), new)
        self.leak.active = False
        self.leak.order_type_ids = self.other_type
        self.assertEqual(self.templates(order), new)
        self.leak.active = True
        self.assertEqual(self.templates(order), new | self.leak)
        self.assertEqual(self.other_type.pan_worksheet_template_ids, new | self.leak)
        self.assertFalse(new.copy().order_type_ids)

    def asked(self, order):
        return order.pan_worksheet_answer_ids.sorted("sequence").mapped("name")

    def questions(self):
        self.template.invalidate_recordset(["question_ids"])
        return self.template.question_ids.mapped("name")

    def test_other_questions_go_to_planned_orders(self):
        planned, filled, started, signed, emptied = (
            self.order(person=self.tech, type=self.boiler.id) for _n in range(5)
        )
        self.answer(filled.pan_worksheet_ids, "Serial number").value_text = "SN 1"
        taken_away = self.answer(emptied.pan_worksheet_ids, "Serial number")
        taken_away.value_text = "SN 1"
        taken_away.value_text = False
        started.pan_started_at = "2026-12-01 08:00:00"
        self.fill(signed.pan_worksheet_ids)
        self.sign(signed)
        old = self.asked(planned)
        kept = self.answer(planned.pan_worksheet_ids, "Remarks")
        sent = []
        self.patch(
            type(self.env["res.users"]),
            "_bus_send",
            lambda user, kind, message, **more: sent.append(message["message"]),
        )
        questions = {q.name: q for q in self.template.question_ids}
        self.template.question_ids = [
            (1, questions["Serial number"].id, {"name": "Number on the label"}),
            (
                1,
                questions["Condition"].id,
                {"option_ids": [(0, 0, {"name": "Broken", "sequence": 9})]},
            ),
            (2, questions["Tenant"].id),
            (0, 0, {"name": "Leaks", "sequence": 0}),
        ]
        self.assertEqual(
            sent,
            [
                "Open work orders with the new questions: 1. "
                "With the old ones, because work was done: 4."
            ],
        )
        self.assertEqual(self.asked(planned), self.questions())
        self.assertIn("Number on the label", self.asked(planned))
        condition = self.answer(planned.pan_worksheet_ids, "Condition")
        self.assertEqual(condition.choice_ids.mapped("name"), ["Good", "Bad", "Broken"])
        self.assertTrue(kept.exists(), "what did not change is not made again")
        for order in (filled, started, signed, emptied):
            self.assertEqual(self.asked(order), old)
        # Nothing else to ask: nothing to say.
        self.template.question_ids = [(1, questions["Remarks"].id, {"sequence": 8})]
        self.template.name = "Another name"
        self.assertEqual(len(sent), 1)
        # Another order of the questions, all of them with the same sequence.
        self.template.question_ids = [
            (1, q.id, {"sequence": 10}) for q in self.template.question_ids
        ]
        self.template.question_ids = [(1, questions["Remarks"].id, {"help": "All"})]
        self.assertEqual(self.asked(planned), self.questions())

    def test_a_template_that_went_to_another_company(self):
        order = self.order(type=self.boiler.id)
        old = self.asked(order)
        other = self.env["res.company"].create({"name": "Second"})
        self.template.company_id = other
        self.template.question_ids = [(0, 0, {"name": "Leaks"})]
        self.assertEqual(self.asked(order), old)

    def test_a_question_in_another_language(self):
        self.env["res.lang"]._activate_lang("nl_NL")
        order = self.order(type=self.boiler.id)
        remarks = self.template.question_ids.filtered(lambda q: q.name == "Remarks")
        self.template.with_context(lang="nl_NL").question_ids = [
            (1, remarks.id, {"name": "Opmerkingen"})
        ]
        answer = self.answer(order.pan_worksheet_ids, "Remarks")
        self.assertEqual(answer.with_context(lang="nl_NL").name, "Opmerkingen")

    def test_a_copy_with_another_type(self):
        order = self.order(type=self.boiler.id)
        self.worksheet(order, self.leak)
        copy = order.copy({"type": self.other_type.id})
        self.assertEqual(self.templates(copy), self.leak)
        self.assertEqual(self.templates(order.copy()), self.template | self.leak)

    def test_only_one_that_asks_something(self):
        order = self.order(person=self.tech)
        self.leak.active = False
        empty = self.env["pan.fsm.worksheet.template"].create({"name": "Empty"})
        for template in (self.leak, empty):
            for user in (self.tech_user, self.planner):
                with self.refused_with(UserError, "is archived or has no questions"):
                    self.worksheet(order, template, user)
