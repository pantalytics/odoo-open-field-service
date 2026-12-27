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


def languages(env):
    """English is what is copied first."""
    return [code for code, _name in env["res.lang"].get_installed() if code != "en_US"]


def copy_texts(source, copies):
    """The texts of ``source`` on its copies of another model, in every other language."""
    names = [n for n, f in source._fields.items() if f.translate and f.store]
    for lang in languages(source.env):
        texts = source.sudo().with_context(lang=lang)
        copies.sudo().with_context(lang=lang).write({n: texts[n] for n in names})


class PanFsmWorksheetLine(models.AbstractModel):
    """What a question asks. A question of a template and its copy on a work order have
    the same of it."""

    _name = "pan.fsm.worksheet.line"
    _description = "Worksheet question"

    _pan_options = None  # the field with what there is to choose from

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

    def _pan_asks(self):
        """What each asks, in every language. To compare a question with its copy."""
        names = self._pan_line_fields()
        texts = [name for name in names if self._fields[name].translate]
        rest = [name for name in names if name not in ("sequence", *texts)]
        asked = {line.id: [[line[name] for name in rest]] for line in self}
        for lang in ["en_US", *languages(self.env)]:
            for line in self.with_context(lang=lang):
                options = line[self._pan_options].sorted(lambda o: (o.sequence, o.id))
                if line.question_type != "choice":
                    options = options.browse()
                asked[line.id].append(
                    ([line[name] for name in texts], [(o.key, o.name) for o in options])
                )
        return asked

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
