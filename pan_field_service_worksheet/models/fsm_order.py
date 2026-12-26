# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import Counter

from odoo import Command, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain

from .pan_fsm_worksheet import IMPORT

# Others read an order with all its fields, without its worksheets.
FIELD_SERVICE = "pan_field_service.group_technician,fieldservice.group_fsm_user_own"


class FSMOrder(models.Model):
    _inherit = "fsm.order"

    pan_worksheet_ids = fields.One2many(
        "pan.fsm.worksheet", "order_id", string="Worksheets", groups=FIELD_SERVICE
    )
    # All of them in one list: the screen fills in answers, not worksheets.
    pan_worksheet_answer_ids = fields.One2many(
        "pan.fsm.worksheet.answer",
        "order_id",
        string="Worksheet answers",
        groups=FIELD_SERVICE,
    )
    pan_can_add_worksheet = fields.Boolean(
        compute="_compute_pan_can_add_worksheet", groups=FIELD_SERVICE
    )

    pan_worksheet_missing = fields.Boolean(compute="_compute_pan_worksheet_missing")

    def _compute_pan_worksheet_missing(self):
        """The customer signs for a worksheet that is complete, so until then there is
        nothing on the screen to sign on. Computed from what is saved."""
        for order in self:
            sheets = order.sudo().pan_worksheet_ids
            order.pan_worksheet_missing = any(sheet._pan_missing() for sheet in sheets)

    @api.depends("is_closed", "signature", "signed_on", "company_id")
    def _compute_pan_can_add_worksheet(self):
        Template = self.env["pan.fsm.worksheet.template"]
        for order in self:
            order.pan_can_add_worksheet = not (
                order.is_closed or order.pan_signed
            ) and bool(Template.search_count(order._pan_worksheet_domain(), limit=1))

    def _pan_worksheet_domain(self):
        return Domain("company_id", "in", (self.company_id.id, False)) & Domain(
            "question_ids", "!=", False
        )

    # The worksheets of its type

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders._pan_worksheets_of_type()
        return orders

    def write(self, vals):
        before = {order: order.type for order in self} if "type" in vals else {}
        res = super().write(vals)
        for order, old in before.items():
            if order.type != old:
                order._pan_worksheets_of_type(old)
        return res

    def _pan_worksheets_of_type(self, old=None):
        """An order gets the worksheets of its type. With another type those of the old
        one go, unless somebody filled something in."""
        if self.env.context.get(IMPORT):
            return
        for order in self.sudo():
            if order.is_closed or order._pan_is_signed():
                continue
            asked = order.type.pan_worksheet_template_ids.filtered(
                lambda t, o=order: (
                    t.active and t.question_ids and t.company_id <= o.company_id
                )
            )
            if old:
                gone = old.sudo().with_context(active_test=False)
                gone = gone.pan_worksheet_template_ids - asked
                order.pan_worksheet_ids.filtered(
                    lambda w, g=gone: (
                        w.template_id in g
                        and not any(a._pan_is_answered() for a in w._pan_asked())
                    )
                ).unlink()
            order._pan_add_worksheets(asked - order.pan_worksheet_ids.template_id)

    def _pan_add_worksheets(self, templates):
        self.env["pan.fsm.worksheet"].create(
            [{"order_id": self.id, "template_id": t.id} for t in templates]
        )

    def copy(self, default=None):
        """The next visit asks the same again, with nothing filled in."""
        copies = super().copy(default)
        for order, new in zip(self, copies, strict=True):
            there = Counter(new.sudo().pan_worksheet_ids.template_id.ids)
            for worksheet in order.sudo().pan_worksheet_ids:
                template = worksheet.template_id
                if there[template.id]:
                    there[template.id] -= 1
                elif template.active and template.company_id <= new.company_id:
                    new._pan_add_worksheets(template)
        return copies

    def unlink(self):
        self.check_access("unlink")
        # The database would take them, and leave their files behind.
        self.sudo().pan_worksheet_ids.unlink()
        return super().unlink()

    def pan_action_add_worksheet(self):
        self.ensure_one()
        self.check_access("write")
        self._pan_check_open()
        self._pan_check_not_signed_off()
        Add = self.env["pan.fsm.worksheet.add"]
        templates = self.env["pan.fsm.worksheet.template"].search(
            self._pan_worksheet_domain()
        )
        only = templates if len(templates) == 1 else templates.browse()
        asked = Add.create({"order_id": self.id, "template_id": only.id})
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Add a worksheet"),
            "res_model": Add._name,
            "res_id": asked.id,
            "views": [(False, "form")],
            "target": "new",
        }

    # Signing and finishing

    def pan_action_sign(self):
        """The save before this press shows the place to sign already. Reading the order
        again after it takes away the name that somebody is typing there."""
        clocks = self.sudo().pan_clock_ids
        res = super().pan_action_sign()
        if res is True and not clocks and self.env.context.get("pan_on_phone"):
            return {"type": "ir.actions.act_window_close", "infos": {"noReload": True}}
        return res

    @api.model
    def _pan_signed_fields(self):
        return super()._pan_signed_fields() | {
            "pan_worksheet_ids",
            "pan_worksheet_answer_ids",
        }

    @api.model
    def _pan_resent_fields(self):
        return super()._pan_resent_fields() | {
            "pan_worksheet_ids",
            "pan_worksheet_answer_ids",
        }

    def _pan_not_twice(self, name, command):
        if name == "pan_worksheet_answer_ids" and command[0] == Command.UPDATE:
            answer = self[name].filtered(lambda a: a.id == command[1])
            if answer:
                changed = self._pan_changed(answer, command[2])
                return changed and Command.update(answer.id, changed)
        return super()._pan_not_twice(name, command)

    def _pan_wait_for_who_signs(self):
        """Somebody else may be signing the order at this moment. The same row written by
        both makes the second one wait, and Odoo then does it again on what is there."""
        if self:
            self.flush_recordset()
            self.env.cr.execute(
                "UPDATE fsm_order SET write_uid = write_uid WHERE id IN %s",
                [tuple(self.ids)],
            )

    def _pan_check_filled_in(self):
        super()._pan_check_filled_in()
        if self.env.su and self.env.context.get(IMPORT):
            return
        missing = []
        for order in self.sudo().filtered(lambda o: not o.is_closed):
            for worksheet in order.pan_worksheet_ids:
                questions = worksheet._pan_missing().mapped("name")
                if questions:
                    missing.append(f"{worksheet.display_name}: {', '.join(questions)}")
        if missing:
            raise UserError(
                self.env._("Answer these questions first.\n%s", "\n".join(missing))
            )

    def _pan_report_worksheets(self):
        """What to print: worksheets with something in them."""
        return self.pan_worksheet_ids.filtered(lambda w: w._pan_report_blocks())
