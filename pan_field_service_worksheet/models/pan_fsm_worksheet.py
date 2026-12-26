# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, UserError

from .importing import is_import
from .pan_fsm_worksheet_line import copy_texts

# From here a text gets its own lines on the report: a row of a table is cut in two at
# the end of a page.
LONG = 500


class PanFsmWorksheet(models.Model):
    """A template on a work order. The questions are copied at that moment, so another
    template later does not change what was filled in or signed."""

    _name = "pan.fsm.worksheet"
    _description = "Worksheet"
    _inherit = ["pan.fsm.resend"]
    _order = "id"
    _check_company_auto = True

    order_id = fields.Many2one(
        "fsm.order", string="Work order", required=True, index=True, ondelete="cascade"
    )
    company_id = fields.Many2one(related="order_id.company_id")
    template_id = fields.Many2one(
        "pan.fsm.worksheet.template",
        string="Worksheet",
        required=True,
        index=True,
        ondelete="restrict",
        check_company=True,
    )
    name = fields.Char(readonly=True, translate=True)
    answer_ids = fields.One2many("pan.fsm.worksheet.answer", "worksheet_id")
    # Of the office or of the type: a technician does not remove it. Not create_uid, which
    # is the technician too when something they did brought it here.
    of_office = fields.Boolean(readonly=True)
    number = fields.Char(string="No.", compute="_compute_number")
    progress = fields.Char(string="Filled in", compute="_compute_progress")
    # Sent again while the first is still being saved.
    _once = models.UniqueIndex("(order_id, pan_key)", "This is saved already.")

    @api.depends("template_id", "order_id.pan_worksheet_ids.template_id")
    def _compute_number(self):
        """Two boilers at one customer: the second one is number 2."""
        for worksheet in self:
            same = worksheet.sudo().order_id.pan_worksheet_ids.filtered(
                lambda w, me=worksheet: w.template_id == me.template_id
            )
            ids = sorted(same._origin.ids)
            later = worksheet._origin.id in ids[1:]
            worksheet.number = later and str(ids.index(worksheet._origin.id) + 1)

    @api.depends("name", "number")
    @api.depends_context("lang")
    def _compute_display_name(self):
        for worksheet in self:
            name = worksheet.name or worksheet.template_id.name or ""
            parts = [name, worksheet.number]
            worksheet.display_name = " ".join(part for part in parts if part)

    def _compute_progress(self):
        for worksheet in self:
            asked = worksheet._pan_asked()
            done = asked.filtered(lambda a: a._pan_is_answered())
            worksheet.progress = f"{len(done)}/{len(asked)}"

    @api.model_create_multi
    def create(self, vals_list):
        imported = is_import(self.env)
        if not imported:
            own = {"order_id", "template_id", "pan_key"}
            vals_list = [{k: v for k, v in x.items() if k in own} for x in vals_list]
            office = not self.env["fsm.order"]._pan_technician_only()
            vals_list = [{**x, "of_office": office} for x in vals_list]
        worksheets = super().create(vals_list)
        worksheets.order_id._pan_wait_for_who_signs()
        worksheets.order_id._pan_check_not_signed_off()
        for worksheet, vals in zip(worksheets, vals_list, strict=True):
            template = worksheet.sudo().template_id
            if not imported and not (template.active and template.question_ids):
                raise UserError(
                    self.env._("%s is archived or has no questions.", template.name)
                )
            if "answer_ids" not in vals:
                worksheet._pan_copy_template()
            if not imported:
                worksheet._pan_note([("", worksheet.display_name)])
        return worksheets

    def _pan_copy_template(self):
        """Nobody but the server writes a question on a work order."""
        self.ensure_one()
        template = self.sudo().template_id
        new = self.sudo().with_context(lang="en_US")
        new.name = template.with_context(lang="en_US").name
        copy_texts(template, new)
        names = self.env["pan.fsm.worksheet.line"]._pan_line_fields()
        Answer = self.env["pan.fsm.worksheet.answer"].sudo()
        Answer = Answer.with_context(lang="en_US")
        questions = template.question_ids.with_context(lang="en_US")
        answers = Answer.create(
            [
                {
                    **{name: question[name] for name in names},
                    "worksheet_id": self.id,
                    "question_id": question.id,
                    "choice_ids": [
                        Command.create({"name": o.name, "sequence": o.sequence})
                        for o in question.option_ids
                        if question.question_type == "choice"
                    ],
                }
                for question in questions
            ]
        )
        for question, answer in zip(questions, answers, strict=True):
            copy_texts(question, answer)
            if answer.choice_ids:
                pairs = zip(question.option_ids, answer.choice_ids, strict=True)
                for option, choice in pairs:
                    copy_texts(option, choice)

    def write(self, vals):
        # The office has the right, because without it Odoo adds no line on the order.
        if vals and not self.env.su:
            raise AccessError(
                self.env._("A worksheet stays as it is. Remove it and add another.")
            )
        orders = self.sudo().order_id.with_env(self.env)
        orders._pan_check_not_signed_off()
        res = super().write(vals)
        self.sudo().order_id.with_env(self.env)._pan_check_not_signed_off()
        return res

    def unlink(self):
        self.check_access("unlink")
        orders = self.sudo().order_id.with_env(self.env)
        orders._pan_wait_for_who_signs()
        orders._pan_check_not_signed_off()
        for worksheet in self:
            answers = worksheet._pan_asked()
            filled = [(a.name, a._pan_text(), "") for a in answers if a._pan_text()]
            worksheet._pan_note([(worksheet.display_name, "")], filled)
        return self._pan_drop()

    def _pan_drop(self):
        """The database would take the answers, and leave their files behind."""
        self.sudo().answer_ids.unlink()
        return super().unlink()

    def pan_action_remove(self):
        """From the phone, where it may be gone already."""
        self.exists().unlink()
        return True

    def _pan_note(self, changes, answers=()):
        """Only of a Done order, and of answers that go with their worksheet always."""
        changes = [(self.env._("Worksheet"), old, new) for old, new in changes]
        self.order_id._pan_note_changes([*changes, *answers], always=bool(answers))

    def _pan_missing(self):
        """The questions that have to be answered and are not."""
        return self.answer_ids.filtered(lambda a: a._pan_is_missing())

    def _pan_asked(self):
        return self.answer_ids.filtered(lambda a: a.question_type != "heading")

    def _pan_report_blocks(self):
        """What the customer reads: headings, rows of answers, photos next to each
        other and signatures. A question without an answer is left out, and a heading
        with nothing under it. What was taken away after signing is there."""
        self.ensure_one()
        kinds = {"heading": "heading", "photo": "photo", "signature": "signature"}
        blocks, heading = [], None
        for answer in self.answer_ids:
            kind = kinds.get(answer.question_type, "answer")
            if kind == "heading":
                heading = answer
                continue
            if not answer._pan_text():
                if not answer._pan_is_corrected():
                    continue
                kind = "answer"
            elif kind == "answer" and len(answer._pan_text()) > LONG:
                kind = "long"
            if heading:
                blocks.append({"kind": "heading", "answers": heading})
                heading = None
            if blocks and blocks[-1]["kind"] == kind:
                blocks[-1]["answers"] |= answer
            else:
                blocks.append({"kind": kind, "answers": answer})
        return blocks
