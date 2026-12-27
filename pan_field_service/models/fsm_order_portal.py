# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import hashlib
import uuid
from datetime import timedelta

from lxml import etree, html
from markupsafe import Markup

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain
from odoo.tools import consteq

from .fsm_order_finish import REPORT

# Only this code fills them in: who has the link, and what the customer was asked or told.
OF_THE_LINK = {
    "pan_portal_token",
    "pan_portal_customer",
    "pan_sign_asked_on",
    "pan_sign_asked_by_id",
}
JUST_NOW = timedelta(minutes=1)


class FSMOrder(models.Model):
    """What the customer sees of an order, on the portal or with a link, and signing
    there.

    A portal user has no right on the model: the controller asks here which orders are
    theirs. The link is a token of the order. It ends when the order is cancelled, and
    when the order goes to another customer.
    """

    _inherit = "fsm.order"

    # Not portal.mixin: that gives the token to everybody who reads the order, and puts
    # it with a way to post on the order in every mail.
    pan_portal_token = fields.Char(copy=False, groups=fields.NO_ACCESS)
    pan_portal_customer = fields.Char(copy=False, groups=fields.NO_ACCESS)
    pan_sign_asked_on = fields.Datetime(
        string="Asked to sign on", copy=False, readonly=True
    )
    pan_sign_asked_by_id = fields.Many2one(
        "res.users", string="Asked to sign by", copy=False, readonly=True
    )
    pan_can_ask_signature = fields.Boolean(compute="_compute_pan_can_ask_signature")
    pan_portal_status = fields.Selection(
        [
            ("planned", "Planned"),
            ("in_progress", "In progress"),
            ("to_sign", "To sign"),
            ("done", "Done"),
            ("cancelled", "Cancelled"),
        ],
        string="Status for the customer",
        compute="_compute_pan_portal_status",
    )

    @api.depends("stage_id", "signature", "signed_on")
    def _compute_pan_can_ask_signature(self):
        for order in self:
            order.pan_can_ask_signature = (
                order._pan_is_done() and not order._origin._pan_is_signed()
            )

    @api.depends("stage_id", "pan_started_at", "pan_sign_asked_on", "signature")
    def _compute_pan_portal_status(self):
        """Not the name of the stage: that is a word of the office."""
        for order in self:
            if order._pan_can_sign_online():
                status = "to_sign"
            elif order._pan_is_done():
                status = "done"
            elif order.is_closed:
                status = "cancelled"
            else:
                status = "in_progress" if order.pan_started_at else "planned"
            order.pan_portal_status = status

    # Who sees what

    @api.model
    def _pan_portal_domain(self, partner):
        """The orders at a location of which this contact, or somebody of their company,
        is the customer or the contact person. Not one the office is still planning."""
        who = partner.commercial_partner_id.id
        return (
            Domain("location_id.owner_id", "child_of", who)
            | Domain("location_id.contact_id", "child_of", who)
        ) & (
            (
                Domain("scheduled_date_start", "!=", False)
                & Domain("person_id", "!=", False)
            )
            | Domain("pan_started_at", "!=", False)
            | Domain("stage_id.is_invoiceable", "=", True)
            | Domain("pan_sign_asked_on", "!=", False)
        )

    def _pan_portal_has_report(self):
        """What a technician is still typing is not for the customer yet."""
        self.ensure_one()
        return self._pan_is_done() or (not self.is_closed and self._pan_is_signed())

    def _pan_as_customer_reads(self):
        """The same page whoever opens it: the language of the customer, the time at the
        location."""
        order = self.sudo()._pan_for_customer()
        return order.with_context(tz=self._pan_site_tz())

    def _pan_site_tz(self):
        self.ensure_one()
        order = self.sudo()
        return (
            order.location_id.partner_id.tz
            or order._pan_workers().user_ids[:1].tz
            or order.company_id.resource_calendar_id.tz
            or "UTC"
        )

    def _pan_portal_report(self):
        """The body of the report, with what other modules put on it."""
        order = self._pan_as_customer_reads()
        content, _kind = order.env["ir.actions.report"]._render_qweb_html(
            REPORT, order.ids
        )
        page = html.fromstring(content).xpath("//div[contains(@class, 'page')]")[0]
        for title in page.xpath("./h2"):
            page.remove(title)  # the page around it has one
        if order._pan_can_sign_online():
            for why in page.xpath(".//p[contains(@class, 'o_pan_unsigned')]"):
                why.getparent().remove(why)
        return Markup(etree.tostring(page, encoding="unicode", method="html"))

    @api.model
    def _pan_seen(self, report):
        """What somebody read, to know at the signature that it is still that."""
        return hashlib.sha256(report.encode()).hexdigest()

    def _get_report_base_filename(self):
        return self.env._("Work order %s", self.name)

    # The link

    def _pan_portal_for(self):
        location = self.location_id
        return f"{location.owner_id.id},{location.contact_id.id or 0}"

    def _pan_is_cancelled(self):
        return self.is_closed and not self._pan_is_done()

    def _pan_portal_url(self, suffix=""):
        """With the token when there is one."""
        self.ensure_one()
        return f"/my/work_orders/{self.id}{suffix}"

    def _pan_portal_link(self, lang):
        """For the mail to the customer, in their language."""
        self.ensure_one()
        order = self.sudo()
        if not order.pan_portal_token or order._pan_portal_for() != (
            order.pan_portal_customer
        ):
            order.pan_portal_token = str(uuid.uuid4())
            order.pan_portal_customer = order._pan_portal_for()
        code = self.env["res.lang"]._get_data(code=lang).url_code
        path = order._pan_portal_url()
        return (
            f"{order.get_base_url()}/{code}{path}?access_token={order.pan_portal_token}"
        )

    @api.model
    def _pan_portal_by_token(self, order_id, token):
        """The order of this link, as superuser, or nothing."""
        order = self.sudo().browse(order_id).exists()
        if (
            not order
            or not isinstance(token, str)
            or not order.pan_portal_token
            or not consteq(order.pan_portal_token.encode(), token.encode())
            or order.pan_portal_customer != order._pan_portal_for()
            or order._pan_is_cancelled()
        ):
            return self.sudo().browse()
        return order

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._pan_check_of_the_link(vals)
        return super().create(vals_list)

    def write(self, vals):
        self._pan_check_of_the_link(vals)
        res = super().write(vals)
        if "stage_id" in vals:
            ended = self.sudo().filtered(
                lambda o: o.pan_portal_token and o._pan_is_cancelled()
            )
            if ended:
                # Also when it is opened again.
                super(FSMOrder, ended).write(dict.fromkeys(OF_THE_LINK, False))
        return res

    def _pan_check_of_the_link(self, vals):
        if not self.env.su and self._pan_fields_of_the_link() & set(vals):
            raise AccessError(
                self.env._("What the customer was sent is not filled in by hand.")
            )

    @api.model
    def _pan_fields_of_the_link(self):
        return OF_THE_LINK

    # Asking the customer to sign

    def _pan_can_sign_online(self):
        """Only finished work: what they sign does not go on after it."""
        self.ensure_one()
        return bool(
            self.sudo().pan_sign_asked_on
            and self._pan_is_done()
            and not self._pan_is_signed()
        )

    def pan_action_ask_signature(self):
        self.ensure_one()
        self.check_access("write")
        self._pan_lock()
        if self._pan_is_signed():
            return self._pan_say(self.env._("%s is signed already.", self.name))
        if not self._pan_is_done():
            raise UserError(self.env._("Finish %s first.", self.name))
        asked = self.pan_sign_asked_on
        if not asked or asked < fields.Datetime.now() - JUST_NOW:
            if not self._pan_ask_signature():
                return self._pan_say(self._pan_cannot_reach("email"))
        return self._pan_say(
            self.env._("%s was asked to sign.", self._pan_who_to_mail().display_name),
            kind="success",
        )

    def _pan_ask_signature(self):
        """Mail the link. False without an address to mail it to."""
        self.ensure_one()
        partner = self._pan_who_to_mail()
        if not partner:
            return False
        self.sudo().write(
            {
                "pan_sign_asked_on": fields.Datetime.now(),
                "pan_sign_asked_by_id": self.env.uid,
            }
        )
        self._pan_mail_customer("mail_template_ask_signature", partner, link=True)
        return True

    def _pan_finish_unsigned(self, reason):
        if self.env.context.get("pan_ask_signature") and not (reason or "").strip():
            reason = self._pan_for_customer().env._("Asked to sign online")
        return super()._pan_finish_unsigned(reason)

    def _pan_send_report(self):
        """With the question to sign the customer gets the link, and the report when
        they signed."""
        asks = self.env.context.get("pan_ask_signature")
        if asks and self._pan_is_done() and not self._pan_is_signed():
            if self._pan_ask_signature():
                return None
        return super()._pan_send_report()

    def _pan_lock(self):
        """Two at the same moment: the second waits, and Odoo then does it again on what
        is there."""
        self.flush_recordset()
        self.env.cr.execute(
            "SELECT id FROM fsm_order WHERE id IN %s FOR UPDATE", [tuple(self.ids)]
        )

    def _pan_sign_online(self, name, signature, seen):
        """Sign as the customer. ``self`` was checked to be theirs. Returns what the page
        says after it: signed, changed or already."""
        self.ensure_one()
        order = self.sudo()
        order._pan_lock()
        if not order._pan_can_sign_online():
            return "already"
        if seen != order._pan_seen(order._pan_portal_report()):
            return "changed"
        asked_by = order.pan_sign_asked_by_id
        if not asked_by.active or asked_by.share:
            asked_by = asked_by.browse(SUPERUSER_ID)
        # The mail with the report comes from who asked for it.
        order = order.with_user(asked_by).sudo()
        order = order.with_context(
            tz=order._pan_site_tz(), lang=asked_by.lang, pan_signs_online=True
        )
        order.write(
            {"signature": signature, "signed_by": name, "pan_unsigned_reason": False}
        )
        order.message_post(
            body=order.env._("%s signed online.", name),
            partner_ids=asked_by.partner_id.ids if asked_by.active else [],
            subtype_xmlid="mail.mt_note",
        )
        order._pan_send_report()
        return "signed"

    def _pan_noted_values(self, vals):
        if self.env.su and self.env.context.get("pan_signs_online"):
            return {}  # not a correction
        return super()._pan_noted_values(vals)
