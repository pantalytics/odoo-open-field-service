# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form

from .common import WorksheetCase


class TestTemplate(WorksheetCase):
    def test_made_on_the_form(self):
        with Form(self.env["pan.fsm.worksheet.template"]) as form:
            form.name = "Pump"
            with form.question_ids.new() as question:
                question.name = "Temperature"
                question.question_type = "number"
                question.unit = "°C"
                question.has_highest = True
                question.highest = 80
            with form.question_ids.new() as question:
                question.name = "Colour"
                question.question_type = "choice"
                for name in ("Red", "Blue"):
                    with question.option_ids.new() as option:
                        option.name = name
        details = form.record.question_ids.mapped("details")
        self.assertEqual(details, ["At most 80 °C", "Red, Blue"])

    def test_what_a_question_needs(self):
        question = {"template_id": self.template.id, "name": "Which one"}
        Question = self.env["pan.fsm.worksheet.question"]
        with self.refused_with(ValidationError, "options to choose from"):
            Question.create({**question, "question_type": "choice"})
        limits = {
            "has_lowest": True,
            "lowest": 5,
            "has_highest": True,
            "highest": 2,
        }
        with self.refused_with(ValidationError, "above the highest"):
            Question.create({**question, "question_type": "number", **limits})
        condition = self.template.question_ids.filtered("option_ids")
        with self.refused_with(ValidationError, "has the option Good twice"):
            condition.option_ids = [(0, 0, {"name": "Good "})]
        # Every option replaced in one save.
        condition.option_ids = [(2, o.id) for o in condition.option_ids] + [
            (0, 0, {"name": "Fair"})
        ]
        with self.refused_with(ValidationError, "options to choose from"):
            condition.option_ids = [(5,)]

    def test_a_copy_has_the_questions(self):
        new = self.template.copy()
        self.assertEqual(new.name, "Boiler check (copy)")
        self.assertEqual(
            new.question_ids.mapped("name"), self.template.question_ids.mapped("name")
        )
        self.assertEqual(new.question_ids.option_ids.mapped("name"), ["Good", "Bad"])
        self.assertFalse(new.question_ids & self.template.question_ids)

    def test_in_use_it_is_archived_not_deleted(self):
        unused = self.template.copy()
        worksheet = self.worksheet()
        with self.refused_with(UserError, "Archive it instead"):
            (unused | self.template).unlink()
        self.template.active = False
        self.assertEqual(worksheet.name, "Boiler check")
        self.assertEqual(self.template.worksheet_count, 1)
        unused.unlink()

    def test_another_question_later_changes_nothing(self):
        worksheet = self.worksheet()
        self.fill(worksheet)
        before = worksheet.answer_ids.mapped(lambda a: (a.name, a.answer, a.limits))
        pressure = self.template.question_ids.filtered(lambda q: q.name == "Pressure")
        pressure.write({"name": "Heat", "unit": "K", "highest": 1.9})
        self.template.question_ids.option_ids.write({"name": "Something else"})
        self.template.name = "Another"
        (self.template.question_ids - pressure).unlink()
        self.env.invalidate_all()
        after = worksheet.answer_ids.mapped(lambda a: (a.name, a.answer, a.limits))
        self.assertEqual(before, after)
        self.assertEqual(worksheet.display_name, "Boiler check")
        self.assertFalse(self.answer(worksheet, "Pressure").out_of_range)
