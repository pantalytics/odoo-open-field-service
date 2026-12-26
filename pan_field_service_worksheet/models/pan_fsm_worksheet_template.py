# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from .importing import is_import


class PanFsmWorksheetTemplate(models.Model):
    """The questions a company asks at one kind of work."""

    _name = "pan.fsm.worksheet.template"
    _description = "Worksheet template"
    _order = "sequence, name, id"

    name = fields.Char(required=True, translate=True)
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one("res.company", index=True)
    question_ids = fields.One2many(
        "pan.fsm.worksheet.question", "template_id", string="Questions", copy=True
    )
    # The other side of Worksheets on the type.
    order_type_ids = fields.Many2many(
        "fsm.order.type",
        "pan_fsm_order_type_worksheet_rel",
        "template_id",
        "type_id",
        string="Order Types",
        copy=False,
        help="A work order of these types gets this worksheet.",
    )
    worksheet_ids = fields.One2many("pan.fsm.worksheet", "template_id")
    worksheet_count = fields.Integer(compute="_compute_worksheet_count")

    def _compute_worksheet_count(self):
        groups = self.env["pan.fsm.worksheet"]._read_group(
            [("template_id", "in", self.ids)], ["template_id"], ["__count"]
        )
        counts = {template.id: count for template, count in groups}
        for template in self:
            template.worksheet_count = counts.get(template._origin.id, 0)

    def _pan_can_ask(self):
        self.ensure_one()
        return self.active and bool(self.question_ids)

    def _pan_questions(self):
        """In their order, also when one was added just now."""
        return self.question_ids.sorted(lambda q: (q.sequence, q.id))

    def _pan_places(self):
        return {q.id: at for t in self for at, q in enumerate(t._pan_questions())}

    @api.model_create_multi
    def create(self, vals_list):
        templates = super().create(vals_list)
        for template in templates:
            types = template.order_type_ids
            asked = types._pan_asked()
            types._pan_ask_open_orders({t: asked[t] - template for t in types})
        return templates

    def write(self, vals):
        """On a type, taken from the archive or with its first question: from now on it
        is asked."""
        if not {"order_type_ids", "question_ids", "active"} & set(vals):
            return super().write(vals)
        types = self.env["fsm.order.type"].search([])
        before = types._pan_asked()
        asked = [self._pan_places(), self.question_ids._pan_asks()]
        res = super().write(vals)
        types.invalidate_recordset(["pan_worksheet_template_ids"])
        types._pan_ask_open_orders(before)
        if "question_ids" in vals and not is_import(self.env):
            if asked != [self._pan_places(), self.question_ids._pan_asks()]:
                self._pan_renew()
        return res

    def _pan_renew(self):
        """Other questions also go to the orders where nobody did anything yet. Work that
        was done stays as it was asked."""
        asking = self.filtered(lambda t: t._pan_can_ask())
        none = self.env["res.company"]
        new, kept = (
            self.env["pan.fsm.worksheet"]
            .sudo()
            .search(
                [("template_id", "in", asking.ids), ("order_id.is_closed", "=", False)]
            )
            # It can be of another company since.
            .filtered(
                lambda w: w.template_id.company_id in (none, w.order_id.company_id)
            )
            ._pan_renew()
        )
        lines = []
        if new:
            count = len(new.order_id)
            lines.append(
                self.env._("Open work orders with the new questions: %s.", count)
            )
        if kept:
            count = len(kept.order_id)
            lines.append(
                self.env._("With the old ones, because work was done: %s.", count)
            )
        if lines:
            self.env.user._bus_send(
                "simple_notification",
                {"type": "info", "message": " ".join(lines), "sticky": bool(kept)},
            )

    def copy_data(self, default=None):
        vals_list = super().copy_data(default)
        if "name" not in (default or {}):
            for template, vals in zip(self, vals_list, strict=True):
                vals["name"] = self.env._("%s (copy)", template.name)
        return vals_list

    @api.ondelete(at_uninstall=False)
    def _unlink_except_in_use(self):
        # Also when it is in use where this user may not look.
        used = self.sudo().filtered("worksheet_ids")
        if used:
            raise UserError(
                self.env._(
                    "%s is on work orders. Archive it instead.",
                    ", ".join(used.mapped("name")),
                )
            )

    def pan_action_worksheets(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "pan_field_service_worksheet.action_worksheet"
        )
        return {**action, "domain": [("template_id", "=", self.id)]}

    def pan_action_preview(self):
        report = "pan_field_service_worksheet.action_report_empty_worksheet"
        return self.env.ref(report).report_action(self, config=False)


class PanFsmWorksheetQuestion(models.Model):
    _name = "pan.fsm.worksheet.question"
    _description = "Worksheet template question"
    _inherit = ["pan.fsm.worksheet.line"]
    _pan_options = "option_ids"
    _order = "sequence, id"

    template_id = fields.Many2one(
        "pan.fsm.worksheet.template", required=True, index=True, ondelete="cascade"
    )
    option_ids = fields.One2many(
        "pan.fsm.worksheet.option", "question_id", string="Options", copy=True
    )
    details = fields.Char(compute="_compute_details")

    @api.depends("limits", "unit", "option_ids.name")
    @api.depends_context("lang")
    def _compute_details(self):
        for question in self:
            details = False
            if question.question_type == "number":
                details = question.limits or question.unit
            elif question.question_type == "choice":
                details = ", ".join(question.option_ids.mapped("name"))
            question.details = details

    @api.constrains("question_type", "option_ids")
    def _check_options(self):
        for question in self:
            if question.question_type == "choice" and not question.option_ids:
                raise ValidationError(
                    self.env._("Give %s the options to choose from.", question.name)
                )
            names = [(option.name or "").strip() for option in question.option_ids]
            twice = next((name for name in names if names.count(name) > 1), None)
            if twice and question.question_type == "choice":
                raise ValidationError(
                    self.env._(
                        "%(question)s has the option %(option)s twice.",
                        question=question.name,
                        option=twice,
                    )
                )

    @api.constrains("question_type", "has_lowest", "lowest", "has_highest", "highest")
    def _check_limits(self):
        for question in self:
            if (
                question.question_type == "number"
                and question.has_lowest
                and question.has_highest
                and question.lowest > question.highest
            ):
                raise ValidationError(
                    self.env._(
                        "The lowest value of %s is above the highest.", question.name
                    )
                )


class PanFsmWorksheetOption(models.Model):
    _name = "pan.fsm.worksheet.option"
    _description = "Worksheet template option"
    _order = "sequence, id"

    question_id = fields.Many2one(
        "pan.fsm.worksheet.question", required=True, index=True, ondelete="cascade"
    )
    sequence = fields.Integer(default=10)
    name = fields.Char(string="Option", required=True, translate=True)
