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
            asked = worksheet._pan_asked() & worksheet.answer_ids._pan_shown()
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
        to_copy = worksheets.browse()
        for worksheet, vals in zip(worksheets, vals_list, strict=True):
            template = worksheet.sudo().template_id
            if not imported and not (template.active and template.question_ids):
                raise UserError(
                    self.env._("%s is archived or has no questions.", template.name)
                )
            if "answer_ids" not in vals:
                to_copy |= worksheet
            if not imported:
                worksheet._pan_note([("", worksheet.display_name)])
        to_copy._pan_copy_template()
        return worksheets

    def _pan_copy_template(self):
        """Nobody but the server writes a question on a work order."""
        for template, worksheets in self.sudo().grouped("template_id").items():
            name = template.with_context(lang="en_US").name
            worksheets.with_context(lang="en_US").write({"name": name})
            copy_texts(template, worksheets)
            worksheets._pan_copy_questions(template._pan_questions())

    def _pan_copy_questions(self, questions):
        """Of the one template of these worksheets. All at once: a template can go to
        hundreds of work orders."""
        names = self.env["pan.fsm.worksheet.line"]._pan_line_fields()
        Answer = self.env["pan.fsm.worksheet.answer"].sudo()
        places = self.template_id._pan_places()
        for question in questions.with_context(lang="en_US"):
            options = question.option_ids
            if question.question_type != "choice":
                options = options.browse()
            values = {
                **{name: question[name] for name in names},
                "sequence": places[question.id],
                "question_id": question.id,
                "choice_ids": [
                    Command.create({"name": o.name, "key": o.key, "sequence": at})
                    for at, o in enumerate(options)
                ],
            }
            answers = Answer.with_context(lang="en_US").create(
                [{**values, "worksheet_id": worksheet.id} for worksheet in self]
            )
            copy_texts(question, answers)
            for at, option in enumerate(options):
                copies = answers.choice_ids.filtered(lambda c, at=at: c.sequence == at)
                copy_texts(option, copies)

    def _pan_same(self, asked):
        """Per worksheet the answers to questions that its template still asks in the same
        way. ``asked``: what they ask now."""
        there = self.answer_ids._pan_asks()
        return {
            worksheet: worksheet.answer_ids.filtered(
                lambda a: a.question_id and asked.get(a.question_id.id) == there[a.id]
            ).sorted(lambda a: (a.sequence, a.id))
            for worksheet in self
        }

    def _pan_renew(self):
        """What the template asks now, of worksheets where nobody did anything yet. Returns
        those, and the ones that stay because work was done."""
        asked = self.template_id.question_ids._pan_asks()
        old = {}
        for worksheet, same in self._pan_same(asked).items():
            questions = worksheet.template_id._pan_questions()
            whole = len(worksheet.answer_ids) == len(same)
            if not whole or [a.question_id.id for a in same] != questions.ids:
                old[worksheet] = same
        changed = self.browse([worksheet.id for worksheet in old])
        # Somebody can be filling one in at this moment.
        changed.order_id._pan_wait_for_who_signs()
        new = changed.filtered(
            lambda w: w.order_id._pan_is_not_begun() and not w._pan_is_touched()
        )
        kept = new.answer_ids.browse([a.id for w in new for a in old[w]])
        (new.answer_ids - kept).unlink()
        for question, answers in kept.grouped("question_id").items():
            place = question.template_id._pan_places()[question.id]
            answers.filtered(lambda a, at=place: a.sequence != at).sequence = place
        for (template, there), group in new.grouped(
            lambda w: (w.template_id, old[w].question_id)
        ).items():
            group._pan_copy_questions(template._pan_questions() - there)
        return new, changed - new

    def _pan_is_touched(self):
        self.ensure_one()
        return any(answer._pan_is_touched() for answer in self.answer_ids)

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
        return self.answer_ids._pan_shown().filtered(lambda a: a._pan_is_missing())

    def _pan_asked(self):
        return self.answer_ids.filtered(lambda a: a.question_type != "heading")

    def _pan_report_blocks(self):
        """What the customer reads: headings, rows of answers, photos next to each
        other and signatures. A question without an answer is left out, and a heading
        with nothing under it. What was taken away after signing is there."""
        self.ensure_one()
        kinds = {"heading": "heading", "photo": "photo", "signature": "signature"}
        blocks, heading = [], None
        for answer in self.answer_ids._pan_shown():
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
