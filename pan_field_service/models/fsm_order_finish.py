# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from markupsafe import Markup

from odoo import fields, models
from odoo.exceptions import UserError

REPORT = "pan_field_service.action_report_work_order"


class FSMOrder(models.Model):
    """Finish: the customer signs, the order closes, the report goes out.

    The signature and the signer's name are OCA's own fields
    (``signature``, ``signed_by``, ``signed_on``), filled in on the phone.
    """

    _inherit = "fsm.order"

    def pan_action_finish(self):
        for order in self:
            if order.is_closed:
                raise UserError(self.env._("%s is already closed.", order.name))
            if not order.signature or not (order.signed_by or "").strip():
                raise UserError(
                    self.env._(
                        "Ask the customer to sign and fill in their name before you finish."
                    )
                )
            if order.pan_timer_running:
                order.pan_action_stop()
            if not order.signed_on:
                order.signed_on = fields.Datetime.now()
            order.action_complete()
            order._pan_send_report()
        return True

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
        if recipients:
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
