# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import textwrap

from odoo import api, fields, models
from odoo.addons.pan_field_service.models.images import PrintableImage
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import float_compare, format_date

from .importing import is_import

# What is filled in, per type of question.
VALUES = {
    "heading": set(),
    "check": {"value_check"},
    "text": {"value_text"},
    "long_text": {"value_text"},
    "number": {"value_number", "number_filled"},
    "date": {"value_date"},
    "choice": {"choice_id"},
    "photo": {"photo"},
    "signature": {"signature", "signature_name"},
}
FILLED_IN = set().union(*VALUES.values())


class PanFsmWorksheetAnswer(models.Model):
    """A question on a work order, as it was asked, and what was filled in."""

    _name = "pan.fsm.worksheet.answer"
    _description = "Worksheet answer"
    _inherit = ["pan.fsm.worksheet.line"]
    _pan_options = "choice_ids"
    _order = "worksheet_id, sequence, id"

    worksheet_id = fields.Many2one(
        "pan.fsm.worksheet", required=True, index=True, ondelete="cascade"
    )
    order_id = fields.Many2one(
        related="worksheet_id.order_id", string="Work order", store=True, index=True
    )
    # Where it came from: another one there changes nothing here.
    question_id = fields.Many2one(
        "pan.fsm.worksheet.question",
        string="Template question",
        index="btree_not_null",
        ondelete="set null",
    )
    choice_ids = fields.One2many(
        "pan.fsm.worksheet.choice", "answer_id", string="Choices"
    )
    options = fields.Json(compute="_compute_options")
    value_check = fields.Selection([("yes", "Yes"), ("no", "No")], string="Yes or no")
    value_text = fields.Text(string="Text")
    value_number = fields.Float(string="Number", digits=(16, 6))
    number_filled = fields.Boolean(help="Zero is an answer, an empty number is not.")
    value_date = fields.Date(string="Date")
    choice_id = fields.Many2one(
        "pan.fsm.worksheet.choice", string="Choice", ondelete="set null"
    )
    photo = PrintableImage(max_width=1920, max_height=1920)
    photo_1024 = fields.Image(
        related="photo",
        string="Photo 1024",
        max_width=1024,
        max_height=1024,
        store=True,
    )
    photo_256 = fields.Image(
        related="photo", string="Photo 256", max_width=256, max_height=256, store=True
    )
    signature = PrintableImage(max_width=1024, max_height=1024)
    signature_name = fields.Char(string="Name")
    signature_on = fields.Datetime(string="Signed on", readonly=True)
    # One higher with every change. A screen sends the one it started from.
    version = fields.Integer(readonly=True)
    filled_by_id = fields.Many2one("res.users", string="Filled in by", readonly=True)
    filled_by_name = fields.Char(
        related="filled_by_id.name", string="Filled in by (name)"
    )
    filled_on = fields.Datetime(string="Filled in on", readonly=True)
    out_of_range = fields.Boolean(compute="_compute_out_of_range")
    answer = fields.Char(compute="_compute_answer")
    may_remove = fields.Boolean(compute="_compute_may_remove")

    @api.depends(
        "number_filled",
        "value_number",
        "has_lowest",
        "lowest",
        "has_highest",
        "highest",
    )
    def _compute_out_of_range(self):
        def compare(one, other):
            return float_compare(one, other, precision_digits=6)

        for answer in self:
            value = answer.value_number
            answer.out_of_range = answer.number_filled and bool(
                (answer.has_lowest and compare(value, answer.lowest) < 0)
                or (answer.has_highest and compare(value, answer.highest) > 0)
            )

    @api.depends(*FILLED_IN)
    @api.depends_context("lang")
    def _compute_answer(self):
        for answer in self:
            answer.answer = answer._pan_text()

    @api.depends("choice_ids.key", "choice_ids.name", "choice_ids.sequence")
    @api.depends_context("lang")
    def _compute_options(self):
        """For the screen: what there is to choose from."""
        for answer in self:
            answer.options = [
                {"id": c.id, "key": c.key, "name": c.name} for c in answer.choice_ids
            ]

    @api.depends_context("uid")
    def _compute_may_remove(self):
        for answer in self:
            answer.may_remove = answer.worksheet_id.has_access("unlink")

    @api.constrains(*FILLED_IN)
    def _check_values(self):
        """The server decides what fits a question, not the screen."""
        for answer in self.with_context(bin_size=True):
            other = FILLED_IN - VALUES[answer.question_type]
            if (
                any(answer[name] for name in other)
                or answer.choice_id.answer_id - answer
            ):
                raise ValidationError(
                    self.env._("This is no answer to %s.", answer.name)
                )

    def write(self, vals):
        if not self.env.su and set(vals) - FILLED_IN - {"version"}:
            raise AccessError(
                self.env._("Only the answers of a worksheet can be changed.")
            )
        if self.env.su and vals and not (FILLED_IN | {"version"}) & set(vals):
            return super().write(vals)  # what is asked, by the server
        if len(self) != 1:
            for answer in self:
                answer.write(vals)
            return True
        vals = dict(vals)
        seen = vals.pop("version", None)
        if "value_number" in vals or "number_filled" in vals:
            number = vals.get("value_number", 0.0)
            filled = number is not False and number is not None
            vals["number_filled"] = bool(vals.get("number_filled", filled))
            if not vals["number_filled"]:
                vals["value_number"] = 0.0
        # Saved already, and sent again by a phone that did not hear it.
        order_model = self.env["fsm.order"]
        vals = order_model._pan_changed(self, vals)
        if not vals:
            return True
        if seen is not None and self._pan_is_newer(seen):
            raise UserError(
                self.env._(
                    "%(user)s changed %(question)s. Read it before you change it.",
                    user=self.sudo().filled_by_id.name,
                    question=self.name,
                )
            )
        self._pan_check_signature_name(vals)
        imported = is_import(self.env)
        if "signature" in vals and not imported:
            # The moment they sign, not one that somebody sends.
            vals["signature_on"] = vals["signature"] and order_model._pan_moment()
        order = self.sudo().order_id.with_env(self.env)
        order._pan_wait_for_who_signs()
        order._pan_check_not_signed_off()
        if order.is_closed and order._pan_technician_only():
            raise UserError(
                self.env._("%s is closed. Ask the office to change it.", order.name)
            )
        old, before = self._pan_text(), self.sudo().filled_by_id
        if FILLED_IN & set(vals) and not imported:
            vals |= {
                "version": self.version + 1,
                "filled_by_id": self.env.uid,
                "filled_on": order_model._pan_moment(),
            }
        # Its size was read just now, and a write leaves that as it was.
        self.invalidate_recordset(["photo", "signature"])
        res = super().write(vals)
        self.worksheet_id.invalidate_recordset(["progress"], flush=False)
        order.invalidate_recordset(["pan_worksheet_missing"], flush=False)
        (order | self.sudo().order_id.with_env(self.env))._pan_check_not_signed_off()
        if not imported:
            new = self._pan_text()
            if old == new and new and {"photo", "signature"} & set(vals):
                new = self.env._("%s, another picture", new)
            # Of somebody else: also before Done.
            other = bool(old and before and before != self.env.user)
            self.order_id._pan_note_changes([(self.name, old, new)], always=other)
        return res

    def _pan_is_newer(self, seen):
        """Whether somebody else changed it after this screen read it."""
        self.ensure_one()
        return self.version != seen and self.sudo().filled_by_id != self.env.user

    def _pan_is_corrected(self):
        """Whether it is another answer than the one the customer signed for."""
        self.ensure_one()
        signed_on = self.sudo().order_id.signed_on
        return bool(signed_on and self.filled_on and self.filled_on > signed_on)

    def unlink(self):
        orders = self.sudo().order_id.with_env(self.env)
        orders._pan_wait_for_who_signs()
        orders._pan_check_not_signed_off()
        return super().unlink()

    def _pan_check_signature_name(self, vals):
        if "signature_name" not in vals or "signature" in vals or self.env.su:
            return
        for answer in self.with_context(bin_size=True):
            if answer.signature and answer.signature_name:
                raise UserError(
                    self.env._(
                        "%s signed this. Remove the signature first.",
                        answer.signature_name,
                    )
                )

    def _pan_is_answered(self):
        self.ensure_one()
        answer = self.with_context(bin_size=True)
        if self.question_type == "number":
            return self.number_filled
        if self.question_type in ("text", "long_text"):
            return bool((self.value_text or "").strip())
        return all(answer[name] for name in VALUES[self.question_type])

    def _pan_is_touched(self):
        """Also half a signature, and an answer that was taken away again."""
        self.ensure_one()
        return bool(
            self.version
            or self.signature_name
            or self.with_context(bin_size=True)._pan_text()
        )

    def _pan_is_missing(self):
        """A signature without a name is of nobody, also when it need not be there."""
        self.ensure_one()
        if self._pan_is_answered() or self.question_type == "heading":
            return False
        drawn = self.with_context(bin_size=True).signature
        return bool(self.required or drawn)

    def _pan_paragraphs(self):
        """A long text in pieces that fit on a page."""
        pieces = []
        for line in self._pan_text().splitlines():
            pieces += textwrap.wrap(line, 400) or ["\u00a0"]
        return pieces

    def _pan_text(self):
        """The answer as a person reads it, in their language."""
        self.ensure_one()
        answer = self.with_context(bin_size=True)
        kind = self.question_type
        if kind == "check" and self.value_check:
            field = self._fields["value_check"]
            return dict(field._description_selection(self.env))[self.value_check]
        if kind in ("text", "long_text"):
            return (self.value_text or "").strip()
        if kind == "number" and self.number_filled:
            return self._pan_number_text(self.value_number)
        if kind == "date" and self.value_date:
            return format_date(self.env, self.value_date)
        if kind == "choice":
            return self.choice_id.name or ""
        if kind == "photo" and answer.photo:
            return self.env._("Photo")
        if kind == "signature" and answer.signature:
            return self.env._("Signed by %s", self.signature_name or "?")
        return ""


class PanFsmWorksheetChoice(models.Model):
    """An option as it was when the question was asked."""

    _name = "pan.fsm.worksheet.choice"
    _description = "Worksheet choice"
    _order = "sequence, id"

    answer_id = fields.Many2one(
        "pan.fsm.worksheet.answer", required=True, index=True, ondelete="cascade"
    )
    sequence = fields.Integer(default=10)
    name = fields.Char(string="Option", required=True, translate=True)
