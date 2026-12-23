# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError

REPORT = "pan_field_service.action_report_work_order"


class FSMOrder(models.Model):
    """Finish: the customer signs, the order closes, the report goes out.

    The signature and the signer's name are OCA's own fields
    (``signature``, ``signed_by``, ``signed_on``), filled in on the phone.
    """

    _inherit = "fsm.order"

    pan_unsigned_reason = fields.Char(
        string="Not signed because", copy=False, readonly=True
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("signature") and not vals.get("signed_on"):
                vals["signed_on"] = fields.Datetime.now()
        return super().create(vals_list)

    def write(self, vals):
        if {"signature", "signed_by", "resolution"} & set(vals):
            self._pan_check_not_signed_off()
        if "signature" in vals and "signed_on" not in vals:
            # The moment they signed, not Finish; and a new one has its own.
            vals = dict(vals)
            vals["signed_on"] = vals["signature"] and fields.Datetime.now()
        return super().write(vals)

    def _pan_check_not_signed_off(self):
        """What the customer signed, and has a report of, a technician does not
        change any more: also not in a tab that was still open."""
        if self.env.su or self.env.user.has_group("fieldservice.group_fsm_dispatcher"):
            return
        for order in self:
            if order.is_closed and order.signature:
                raise UserError(
                    self.env._(
                        "The customer signed %s. Ask the office to reopen it first.",
                        order.name,
                    )
                )

    def _pan_open_finish(self, clock, finish=False, unsigned=False):
        self.ensure_one()
        asked = self.env["pan.fsm.finish"].create(
            {"order_id": self.id, "finish": finish, "unsigned": unsigned}
        )
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Finish") if finish else self.env._("Stop"),
            "res_model": asked._name,
            "res_id": asked.id,
            "views": [(False, "form")],
            "target": "new",
        }

    def pan_action_finish(self):
        for order in self:
            order._pan_check_open()
            if not order.signature or not (order.signed_by or "").strip():
                raise UserError(
                    self.env._(
                        "Ask the customer to sign and fill in their name before you finish."
                    )
                )
            clock = order.sudo().pan_clock_ids.filtered(
                lambda c: c.user_id == self.env.user
            )
            if clock and len(self) == 1 and clock._pan_is_forgotten():
                return order._pan_open_finish(clock, finish=True)
            order._pan_finish()
        return self._pan_after_finish()

    def pan_action_finish_unsigned(self):
        """Nobody home, or a customer who does not sign: say why."""
        self._pan_check_open()
        return self._pan_open_finish(None, finish=True, unsigned=True)

    def _pan_finish_unsigned(self, reason):
        self._pan_check_open()
        reason = (reason or "").strip()
        if not reason:
            raise UserError(self.env._("Fill in why there is no signature."))
        self.sudo().pan_unsigned_reason = reason
        self._pan_finish()
        return self._pan_after_finish()

    def _pan_check_open(self):
        for order in self:
            if order.is_closed:
                raise UserError(self.env._("%s is already closed.", order.name))

    def _pan_finish(self):
        self.ensure_one()
        if self.signature and not self.signed_on:
            self.signed_on = fields.Datetime.now()
        if self.signature and self.pan_unsigned_reason:
            self.sudo().pan_unsigned_reason = False
        self.action_complete()  # stops the clocks
        self._pan_send_report()

    def _pan_after_finish(self):
        """Back to the list: the next job is there."""
        action = self.pan_action_my_work_today()
        action["target"] = "main"
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "success",
                "message": self.env._(
                    "%s is done.", ", ".join(self.mapped("display_name"))
                ),
                "next": action,
            },
        }

    def _pan_report_recipients(self):
        location = self.location_id
        partners = location.owner_id | location.contact_id
        return partners.filtered("email")

    def _pan_send_report(self):
        self.ensure_one()
        content, _kind = self.env["ir.actions.report"]._render_qweb_pdf(
            REPORT, res_ids=self.ids
        )
        filename = self.env._("Work order %s.pdf", self.name)
        recipients = self._pan_report_recipients()
        if recipients and not self.signature:
            body = self.env._(
                "Here is the report of work order %s. Thank you.", self.name
            )
        elif recipients:
            body = self.env._(
                "Here is the report of work order %(order)s, signed by %(signer)s. Thank you.",
                order=self.name,
                signer=self.signed_by,
            )
        else:
            body = self.env._(
                "Work order %s is done. The customer has no email address, so the report was not mailed.",
                self.name,
            )
        return self.message_post(
            body=Markup("<p>%s</p>") % body,
            subject=self.env._("Work order %s", self.name),
            partner_ids=recipients.ids,
            attachments=[(filename, content)],
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
