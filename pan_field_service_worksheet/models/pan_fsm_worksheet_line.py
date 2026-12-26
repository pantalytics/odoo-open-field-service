# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.tools import float_repr
from odoo.tools.misc import formatLang


def number_text(env, value):
    """2 and 1.25 as the reader writes them, not 2.00."""
    text = float_repr(value, 6).rstrip("0")
    decimals = len(text.partition(".")[2])
    return formatLang(env, value, digits=decimals)


def copy_texts(source, new):
    """The texts of ``source`` on its copy of another model, in every language."""
    source = source.sudo().with_context(lang="en_US")
    lines = [name for name, field in source._fields.items() if field.type == "one2many"]
    source.copy_translations(new.sudo(), excluded=lines)


class PanFsmWorksheetLine(models.AbstractModel):
    """What a question asks. A question of a template and its copy on a work order have
    the same of it."""

    _name = "pan.fsm.worksheet.line"
    _description = "Worksheet question"

    name = fields.Char(string="Question", required=True, translate=True)
    question_type = fields.Selection(
        [
            ("heading", "Heading"),
            ("check", "Yes or no"),
            ("text", "Text"),
            ("long_text", "Long text"),
            ("number", "Number"),
            ("date", "Date"),
            ("choice", "Choice"),
            ("photo", "Photo"),
            ("signature", "Signature"),
        ],
        string="Type",
        required=True,
        default="check",
    )
    sequence = fields.Integer(default=10)
    help = fields.Char(string="Help", translate=True)
    required = fields.Boolean()
    unit = fields.Char(translate=True)
    # Zero can be a limit too.
    has_lowest = fields.Boolean(string="Lowest value")
    lowest = fields.Float(string="Lowest", digits=(16, 6))
    has_highest = fields.Boolean(string="Highest value")
    highest = fields.Float(string="Highest", digits=(16, 6))
    limits = fields.Char(compute="_compute_limits")

    @api.depends(
        "question_type",
        "unit",
        "has_lowest",
        "lowest",
        "has_highest",
        "highest",
    )
    @api.depends_context("lang")
    def _compute_limits(self):
        for line in self:
            line.limits = line._pan_limits()

    def _pan_limits(self):
        if self.question_type != "number":
            return False
        lowest = self._pan_number_text(self.lowest)
        highest = self._pan_number_text(self.highest)
        if self.has_lowest and self.has_highest:
            return self.env._(
                "%(lowest)s to %(highest)s",
                lowest=number_text(self.env, self.lowest),
                highest=highest,
            )
        if self.has_lowest:
            return self.env._("At least %s", lowest)
        if self.has_highest:
            return self.env._("At most %s", highest)
        return False

    def _pan_number_text(self, value):
        """With its unit."""
        return " ".join(p for p in (number_text(self.env, value), self.unit) if p)

    @api.model
    def _pan_line_fields(self):
        """What goes along to a work order."""
        return [
            "name",
            "question_type",
            "sequence",
            "help",
            "required",
            "unit",
            "has_lowest",
            "lowest",
            "has_highest",
            "highest",
        ]
