# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Questions that are only shown at some answer to an earlier one of the same worksheet.

A question points at another by its ``key`` and not by its id: a question that is not saved
yet has one, a copy of the template keeps it, and so does the copy on a work order.
The same rule for the screens is ``shownAnswers`` in pan_field_service,
static/src/shared/answers.js."""

from uuid import uuid4

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import SQL

from .importing import is_import
from .pan_fsm_worksheet_answer import FILLED_IN

KEY = "pan_worksheet_whole"
# An object, so that nobody sends it over RPC. The template looks at the end of a save:
# halfway one, two questions that change places are both in the wrong one.
WHOLE = object()


def new_key(_model=None):
    return uuid4().hex


def key_from_id(model):
    """What was there before there were keys."""
    table = SQL.identifier(model._table)
    model.env.cr.execute(
        SQL("UPDATE %s SET key = id::varchar WHERE key IS NULL", table)
    )


class PanFsmWorksheetLine(models.AbstractModel):
    _inherit = "pan.fsm.worksheet.line"

    key = fields.Char()
    condition_key = fields.Char(string="Only when")
    # Of Yes or no: yes, no. Of a Choice: the keys of options. Of the rest nothing: then
    # it is about whether something is filled in.
    condition_values = fields.Json(string="Only at these answers")

    @api.model
    def _pan_line_fields(self):
        return [
            *super()._pan_line_fields(),
            "key",
            "condition_key",
            "condition_values",
        ]


class PanFsmWorksheetTemplate(models.Model):
    _inherit = "pan.fsm.worksheet.template"

    @api.model_create_multi
    def create(self, vals_list):
        whole = self.with_context(**{KEY: WHOLE})
        templates = super(PanFsmWorksheetTemplate, whole).create(vals_list)
        templates = templates.with_env(self.env)
        templates._pan_check_conditions()
        return templates

    def write(self, vals):
        if "question_ids" not in vals:
            return super().write(vals)
        whole = self.with_context(**{KEY: WHOLE})
        res = super(PanFsmWorksheetTemplate, whole).write(vals)
        self._pan_check_conditions()
        return res

    def _pan_check_conditions(self):
        """Whatever was changed, moved or taken away: a question that nobody can get to see
        is not saved."""
        if self.env.context.get(KEY) is WHOLE:
            return
        for template in self.exists():
            earlier, names = {}, {q.key: q.name for q in template.question_ids}
            for question in template._pan_questions():
                if question.condition_key:
                    question._pan_check_condition(earlier, names)
                earlier[question.key] = question


class PanFsmWorksheetQuestion(models.Model):
    _inherit = "pan.fsm.worksheet.question"

    key = fields.Char(required=True, default=new_key)
    options = fields.Json(string="Its options", compute="_compute_options")
    _key_once = models.UniqueIndex(
        "(template_id, key)", "This question is there already."
    )

    def _init_column(self, column_name):
        if column_name == "key":
            return key_from_id(self)
        return super()._init_column(column_name)

    @api.depends("option_ids.key", "option_ids.name", "option_ids.sequence")
    @api.depends_context("lang")
    def _compute_options(self):
        """For the screen of a question that depends on this one."""
        for question in self:
            options = question.option_ids.sorted("sequence")
            question.options = [{"key": o.key, "name": o.name or ""} for o in options]

    def _pan_values(self):
        """What there is to choose from in a condition on this question."""
        self.ensure_one()
        if self.question_type == "check":
            return ["yes", "no"]
        if self.question_type == "choice":
            return self.option_ids.mapped("key")
        return []

    def _pan_check_condition(self, earlier, names):
        """``earlier``: the questions before this one by key, ``names``: those of all."""
        source = earlier.get(self.condition_key)
        if source is None and self.condition_key in names:
            raise ValidationError(
                self.env._(
                    "%(question)s is only shown at an answer to %(other)s, so it has to come after it.",
                    question=self.name,
                    other=names[self.condition_key],
                )
            )
        there = source._pan_values() if source is not None else []
        chosen = self.condition_values or []
        if type(chosen) is not list or any(type(value) is not str for value in chosen):
            chosen = [""]
        if there and set(there).isdisjoint(chosen):
            raise ValidationError(
                self.env._(
                    "Choose at which answers to %(other)s %(question)s is shown.",
                    question=self.name,
                    other=source.name,
                )
            )
        if (
            source is None
            or source.question_type == "heading"
            or set(chosen) - set(there)
        ):
            raise ValidationError(
                self.env._("Choose again when %s is shown.", self.name)
            )

    def _pan_condition_text(self):
        """On paper, where nothing can be hidden."""
        self.ensure_one()
        if not self.condition_key:
            return ""
        source = self.template_id.question_ids.filtered(
            lambda q: q.key == self.condition_key
        )
        chosen = self.condition_values or []
        if source.question_type == "check":
            names = {"yes": self.env._("Yes"), "no": self.env._("No")}
            answers = [name for value, name in names.items() if value in chosen]
        elif source.question_type == "choice":
            answers = source.option_ids.filtered(lambda o: o.key in chosen)
            answers = answers.mapped("name")
        else:
            answers = [self.env._("filled in")]
        return self.env._(
            "Only when %(question)s: %(answers)s",
            question=source.name,
            answers=", ".join(answers),
        )

    @api.model_create_multi
    def create(self, vals_list):
        questions = super().create(vals_list)
        questions.template_id._pan_check_conditions()
        return questions

    def write(self, vals):
        before = self.template_id
        res = super().write(vals)
        (before | self.template_id)._pan_check_conditions()
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_pointed_at(self):
        for question in self:
            pointing = question.template_id.question_ids - self
            pointing = pointing.filtered(
                lambda q, key=question.key: q.condition_key == key
            )
            if pointing:
                raise UserError(
                    self.env._(
                        "%(questions)s is only shown at an answer to %(other)s. Change that first.",
                        questions=", ".join(pointing.mapped("name")),
                        other=question.name,
                    )
                )


class PanFsmWorksheetOption(models.Model):
    _inherit = "pan.fsm.worksheet.option"

    key = fields.Char(required=True, default=new_key)
    _key_once = models.UniqueIndex(
        "(question_id, key)", "This option is there already."
    )

    def _init_column(self, column_name):
        if column_name == "key":
            return key_from_id(self)
        return super()._init_column(column_name)

    def write(self, vals):
        before = self.question_id.template_id
        res = super().write(vals)
        (before | self.question_id.template_id)._pan_check_conditions()
        return res

    def unlink(self):
        templates = self.question_id.template_id
        res = super().unlink()
        templates._pan_check_conditions()
        return res


class PanFsmWorksheet(models.Model):
    _inherit = "pan.fsm.worksheet"

    shown_answer_ids = fields.One2many(
        "pan.fsm.worksheet.answer",
        string="Answers shown",
        compute="_compute_shown_answer_ids",
    )

    def _compute_shown_answer_ids(self):
        for worksheet in self:
            worksheet.shown_answer_ids = worksheet.answer_ids._pan_shown()


class PanFsmWorksheetAnswer(models.Model):
    _inherit = "pan.fsm.worksheet.answer"

    def _init_column(self, column_name):
        if column_name != "key":
            return super()._init_column(column_name)
        self.env.cr.execute(
            """UPDATE pan_fsm_worksheet_answer SET key = question_id::varchar
                WHERE key IS NULL AND question_id IS NOT NULL"""
        )

    def _pan_shown(self):
        """The ones that are asked, of whole worksheets. One whose condition points at
        nothing before it is asked: rather one too many than one that nobody sees."""
        if not any(answer.condition_key for answer in self):
            return self
        shown = []
        for answers in self.grouped("worksheet_id").values():
            earlier = {}
            for answer in answers.sorted("sequence"):
                source, is_shown = earlier.get(answer.condition_key, (None, True))
                if source is not None and is_shown:
                    is_shown = source._pan_opens(answer)
                if is_shown:
                    shown.append(answer.id)
                if answer.key:
                    earlier[answer.key] = (answer, is_shown)
        return self.browse(shown)

    def _pan_opens(self, other):
        """Whether what is filled in here is what ``other`` waits for."""
        self.ensure_one()
        if self.question_type == "check":
            return self.value_check in (other.condition_values or [])
        if self.question_type == "choice":
            return bool(self.choice_id) and self.choice_id.key in (
                other.condition_values or []
            )
        return bool(self._pan_is_answered())

    def write(self, vals):
        """After signing the office can bring back an answer that the customer did not see,
        or take away one they did. That is on the report and in the note."""
        if len(self) != 1 or not FILLED_IN & set(vals) or is_import(self.env):
            return super().write(vals)
        sheet = self.sudo().worksheet_id
        before = sheet.answer_ids._pan_shown()
        res = super().write(vals)
        after = sheet.answer_ids._pan_shown()
        if before == after:
            return res
        came = (after - before - self).filtered(lambda a: a._pan_text())
        gone = (before - after - self).filtered(lambda a: a._pan_text())
        if sheet.order_id.signed_on:
            came.write({"filled_on": self.env["fsm.order"]._pan_moment()})
        changes = [(a.name, "", a._pan_text()) for a in came.with_env(self.env)]
        changes += [(a.name, a._pan_text(), "") for a in gone.with_env(self.env)]
        self.order_id._pan_note_changes(changes)
        return res


class PanFsmWorksheetChoice(models.Model):
    _inherit = "pan.fsm.worksheet.choice"

    key = fields.Char()

    def _init_column(self, column_name):
        if column_name != "key":
            return super()._init_column(column_name)
        self.env.cr.execute(
            """UPDATE pan_fsm_worksheet_choice c SET key = o.id::varchar
                 FROM pan_fsm_worksheet_answer a, pan_fsm_worksheet_option o
                WHERE c.key IS NULL AND a.id = c.answer_id
                  AND o.question_id = a.question_id
                  AND o.name->>'en_US' = c.name->>'en_US'"""
        )
