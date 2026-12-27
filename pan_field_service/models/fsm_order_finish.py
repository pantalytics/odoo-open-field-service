# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging

from markupsafe import Markup

from odoo import Command, api, fields, models
from odoo.addons.base.models.ir_qweb import QWebError
from odoo.exceptions import UserError

from . import languages
from .fsm_order import STAGE_NEW

_logger = logging.getLogger(__name__)

REPORT = "pan_field_service.action_report_work_order"


class FSMOrder(models.Model):
    """Finish: the customer signs, the order closes, the report goes out.

    The signature and the signer's name are OCA's own fields
    (``signature``, ``signed_by``, ``signed_on``), filled in on the phone.
    """

    _inherit = "fsm.order"

    # As it is saved: a form that is being signed can still be typed in.
    pan_signed = fields.Boolean(compute="_compute_pan_signed")
    pan_signer_saved = fields.Boolean(compute="_compute_pan_signed")
    pan_on_order = fields.Boolean(compute="_compute_pan_on_order")
    # The reports that went to the customer.
    pan_report_ids = fields.Many2many(
        "ir.attachment",
        "pan_fsm_order_report_rel",
        "order_id",
        "attachment_id",
        copy=False,
        groups=fields.NO_ACCESS,
    )
    pan_unsigned_reason = fields.Char(
        string="Not signed because", copy=False, readonly=True
    )

    @api.depends("signature", "signed_on", "signed_by")
    def _compute_pan_signed(self):
        for order in self:
            saved = order._origin
            order.pan_signed = bool(saved) and saved._pan_is_signed()
            order.pan_signer_saved = order.pan_signed and bool(saved._pan_signer())

    @api.depends_context("uid")
    @api.depends("person_id", "person_ids")
    def _compute_pan_on_order(self):
        for order in self:
            order.pan_on_order = self.env.user in order._pan_workers().user_ids

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("signature") and not vals.get("signed_on"):
                vals["signed_on"] = fields.Datetime.now()
        return super().create(vals_list)

    def write(self, vals):
        if "signature" in vals and "signed_on" not in vals:
            # The moment they signed, not Finish; and a new one has its own.
            vals = dict(vals)
            vals["signed_on"] = vals["signature"] and fields.Datetime.now()
        return super().write(vals)

    def _pan_open_finish(self, name, **asked):
        self.ensure_one()
        asked = self.env["pan.fsm.finish"].create({"order_id": self.id, **asked})
        return {
            "type": "ir.actions.act_window",
            "name": name,
            "res_model": asked._name,
            "res_id": asked.id,
            "views": [(False, "form")],
            "target": "new",
        }

    def pan_action_finish(self):
        if self and all(order.is_closed for order in self):
            text = self.env._("%s is already closed.", ", ".join(self.mapped("name")))
            return self._pan_to_my_work(text, kind="warning")
        for order in self:
            order._pan_check_open()
            # Until those are answered there may be no place to sign.
            order._pan_check_filled_in()
            if not order.signature or not order._pan_signer():
                raise UserError(
                    self.env._(
                        "Ask the customer to sign and fill in their name before you finish."
                    )
                )
            order._pan_finish()
        return self._pan_after_finish()

    def pan_action_finish_unsigned(self):
        """Nobody home, or a customer who does not sign: say why."""
        self._pan_check_open()
        self._pan_check_filled_in()
        return self._pan_open_finish(self.env._("Finish"), finish=True, unsigned=True)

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
        self.check_access("write")
        self._pan_check_filled_in()
        order = self.sudo()  # still the user's name on it
        if order.signature and not order.signed_on:
            order.signed_on = fields.Datetime.now()
        if order.signature and order.pan_unsigned_reason:
            order.pan_unsigned_reason = False
        order.action_complete()  # stops the clocks
        self._pan_send_report()

    def pan_action_complete(self):
        """Complete, for who plans: other apps read what is linked to the order
        then, a helpdesk ticket for one, which the planner may not."""
        self.check_access("write")
        self._pan_check_may_set_stage()
        action = self.sudo().action_complete()
        model = isinstance(action, dict) and action.get("res_model")
        if model and self.env[model].has_access("create"):
            return action
        return True

    # Can't do

    def _pan_check_on_order(self):
        for order in self:
            if not order.pan_on_order:
                raise UserError(self.env._("You are not on %s.", order.name))

    def pan_action_cant_do(self):
        self._pan_check_on_order()
        self._pan_check_open()
        self._pan_check_not_signed_off()
        return self._pan_open_finish(self.env._("Can't do"), cant_do=True)

    def _pan_cant_do(self, reason):
        """Back to the planner: without this technician, and without a plan
        when nobody else is on it."""
        self.check_access("write")
        self._pan_check_on_order()
        self._pan_check_open()
        self._pan_check_not_signed_off()
        reason = (reason or "").strip()
        if not reason:
            raise UserError(self.env._("Fill in why you can't do it."))
        order, me = self.sudo(), self.env.user
        workers = order.person_id | order.person_ids
        others = workers.filtered(lambda w: me not in w.partner_id.user_ids)
        stay = order.person_id & others or others[:1]
        vals = {
            "person_id": stay.id,
            "person_ids": [Command.set((order.person_ids & others).ids)],
        }
        if not others:
            vals |= {
                "scheduled_date_start": False,
                "scheduled_date_end": False,
                "pan_started_at": False,
                "pan_stopped_at": False,
                "stage_id": (
                    self._pan_stage(STAGE_NEW) or order._default_stage_id()
                ).id,
            }
        after = self._pan_to_my_work(self._pan_who_has_it_now(others))
        order.write(vals)
        planner = order.create_uid.filtered(lambda u: u.active and not u.share) - me
        lang = languages.reads(self.env, (planner or me).partner_id, order.company_id)
        reader = order.with_context(lang=lang)
        reader.message_post(
            body=Markup("%s<br/>%s")
            % (
                reader.env._(
                    "%(user)s can't do this: %(reason)s", user=me.name, reason=reason
                ),
                reader._pan_who_has_it_now(others),
            ),
            partner_ids=planner.partner_id.ids,
            subtype_xmlid="mail.mt_note",
        )
        return after

    def _pan_who_has_it_now(self, others):
        if not others:
            return self.env._("%s is back with the planner.", self.display_name)
        return self.env._(
            "%(order)s is with %(names)s now.",
            order=self.display_name,
            names=", ".join(others.mapped("name")),
        )

    def _pan_after_finish(self):
        return self._pan_to_my_work(
            self.env._("%s is done.", ", ".join(self.mapped("display_name")))
        )

    def _pan_to_my_work(self, message, kind="success"):
        """Back to the list: the next job is there."""
        action = self.pan_action_my_work_today()
        action["target"] = "main"
        return self._pan_say(message, kind, after=action)

    def _pan_for_customer(self):
        """In the language of the customer: the report and the mail with it."""
        self.ensure_one()
        order = self.sudo()
        customer = order.location_id.owner_id
        lang = languages.reads(self.env, customer, order.company_id)
        return self.with_context(lang=lang)

    def _pan_report_recipients(self):
        location = self.location_id
        partners = location.owner_id | location.contact_id
        return partners.filtered("email")

    def _pan_send_report(self):
        self.ensure_one()
        try:
            with self.env.cr.savepoint():
                content, _kind = self.env["ir.actions.report"]._render_qweb_pdf(
                    REPORT, res_ids=self.ids
                )
        except (UserError, QWebError):
            # The work is done and the customer signed: that stands.
            _logger.exception("No report of work order %s", self.name)
            self._pan_note(
                self.env._(
                    "The report could not be made, so nothing was mailed to the customer. Print it and send it."
                )
            )
            return
        recipients = self._pan_report_recipients()
        # The customer reads it, or else the office.
        reader = self._pan_for_customer() if recipients else self
        filename = reader.env._("Work order %s.pdf", self.name)
        if recipients and not self.signature:
            body = reader.env._(
                "Here is the report of work order %s. Thank you.", self.name
            )
        elif recipients:
            body = reader.env._(
                "Here is the report of work order %(order)s, signed by %(signer)s. Thank you.",
                order=self.name,
                signer=self.signed_by,
            )
        else:
            body = self.env._(
                "Work order %s is done. The customer has no email address, so the report was not mailed.",
                self.name,
            )
        message = reader.message_post(
            body=Markup("<p>%s</p>") % body,
            subject=reader.env._("Work order %s", self.name),
            partner_ids=recipients.ids,
            attachments=[(filename, content)],
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
        links = [Command.link(report.id) for report in message.sudo().attachment_ids]
        self.sudo().pan_report_ids = links
        return message
