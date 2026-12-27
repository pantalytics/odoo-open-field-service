# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import hashlib
from datetime import UTC, datetime, timedelta

from markupsafe import Markup

from odoo import api, fields, models
from odoo.addons.base.models.ir_qweb import QWebError
from odoo.exceptions import AccessError, UserError
from odoo.tools import format_date, format_datetime, format_time

from . import languages
from .fsm_order_portal import JUST_NOW
from .pan_fsm_repeat import MAKING

OF_THE_APPOINTMENT = {"pan_told_start", "pan_told_on"}
PLAN = {
    "scheduled_date_start",
    "scheduled_date_end",
    "scheduled_duration",
    "person_id",
    "stage_id",
}


class FSMOrder(models.Model):
    """What the customer hears: the appointment, and that the technician is on the way.

    To one person, the contact at the location or else the customer, in their language.
    """

    _inherit = "fsm.order"

    pan_told_start = fields.Datetime(
        string="Appointment sent for", copy=False, readonly=True
    )
    pan_told_on = fields.Datetime(
        string="Appointment sent on", copy=False, readonly=True
    )
    pan_appointment_news = fields.Selection(
        [
            ("confirmed", "Confirmed"),
            ("changed", "Changed"),
            ("cancelled", "Cancelled"),
        ],
        string="Appointment",
        compute="_compute_pan_appointment_news",
    )

    @api.depends("scheduled_date_start", "pan_told_start", "stage_id")
    def _compute_pan_appointment_news(self):
        """What there is to tell. After the appointment nothing is."""
        now = fields.Datetime.now()
        for order in self:
            told, start = order.pan_told_start, order.scheduled_date_start
            news = False
            if order.is_closed or not start:
                off = not order._pan_is_done()
                news = "cancelled" if off and told and told > now else False
            elif start > now:
                news = "changed" if told and told != start else "confirmed"
            order.pan_appointment_news = news

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders._pan_plan_changed()
        return orders

    def write(self, vals):
        res = super().write(vals)
        if PLAN & set(vals):
            self._pan_plan_changed()
        return res

    @api.model
    def _pan_fields_of_the_link(self):
        return super()._pan_fields_of_the_link() | OF_THE_APPOINTMENT

    # The appointment

    def _pan_plan_changed(self):
        """For a company that wants it, by itself. Not from the system: an import or a
        scheduled action plans hundreds."""
        context = self.env.context
        if self.env.su or context.get("tracking_disable") or context.get("import_file"):
            return
        # A change of a whole series only reaches who heard of that visit before.
        series = context.get("pan_repeat_making") is MAKING
        for order in self:
            if not order.company_id.sudo().pan_mail_appointment:
                continue
            if series and not order.pan_told_start:
                continue
            news = order.pan_appointment_news
            if news == "cancelled":
                # Without a date there will be another one.
                tell = order.is_closed
            else:
                new = order.pan_told_start != order.scheduled_date_start
                tell = news and new and order.person_id
            if tell:
                order._pan_tell_by_itself(news)

    def _pan_tell_by_itself(self, news):
        """The plan stands, also when the mail does not go."""
        try:
            with self.env.cr.savepoint():
                why = None if self._pan_send_appointment(news) else ""
        except (UserError, QWebError) as error:
            why = str(error)
        if why is not None:
            self._pan_note(why or self._pan_cannot_reach("email"))

    def pan_action_send_appointment(self):
        self.ensure_one()
        self.check_access("write")
        if self._pan_technician_only():
            raise AccessError(self.env._("The office sends the appointment."))
        self._pan_lock()
        news = self.pan_appointment_news
        just = self.pan_told_on
        partner = self._pan_who_to_mail()
        told = not news or (news == "confirmed" and self.pan_told_start)
        if told and just and just > fields.Datetime.now() - JUST_NOW:
            pass  # pressed twice
        elif not news:
            raise UserError(self.env._("There is no appointment to come."))
        elif not self._pan_send_appointment(news):
            return self._pan_say(self._pan_cannot_reach("email"))
        return self._pan_say(
            self.env._("Sent to %s.", partner.display_name), kind="success"
        )

    def _pan_send_appointment(self, news):
        self.ensure_one()
        partner = self._pan_who_to_mail()
        if not partner:
            return False
        cancelled = news == "cancelled"
        start = self.pan_told_start if cancelled else self.scheduled_date_start
        end = False if cancelled else self.scheduled_date_end
        reader = self._pan_reader(partner)
        self.sudo().write(
            {
                "pan_told_start": False if cancelled else start,
                "pan_told_on": fields.Datetime.now(),
            }
        )
        self._pan_mail_customer(
            f"mail_template_appointment_{news}",
            partner,
            attachments=[
                (
                    reader.env._("Appointment.ics"),
                    reader._pan_ics(start, end, cancelled),
                )
            ],
            pan_when=reader._pan_when(start, end),
            pan_technician=self.sudo().person_id.name,
        )
        return True

    def _pan_when(self, start, end=False):
        """The day and the time, as the clock at the location shows it."""
        if not start:
            return ""
        tz = self._pan_site_tz()
        here = self.with_context(tz=tz)
        day = fields.Date.context_today(here, start)
        text = f"{format_date(self.env, day, date_format='full')}, "
        text += format_time(self.env, start, tz=tz, time_format="short")
        if end and end > start:
            if fields.Date.context_today(here, end) != day:
                last = format_datetime(self.env, end, tz=tz, dt_format="short")
            else:
                last = format_time(self.env, end, tz=tz, time_format="short")
            text += f" - {last}"
        return text

    def _pan_when_short(self):
        start = self.scheduled_date_start
        if not start:
            return ""
        tz = self._pan_site_tz()
        return format_datetime(self.env, start, tz=tz, dt_format="short")

    def _pan_ics(self, start, end, cancelled=False):
        """For the calendar of the customer. The same appointment keeps its place there
        when it changes."""
        order = self.sudo()
        stamp = "%Y%m%dT%H%M%SZ"
        now = fields.Datetime.now()
        uuid = self.env["ir.config_parameter"].sudo().get_param("database.uuid")
        uid = hashlib.sha256(f"{uuid} fsm.order {order.id}".encode()).hexdigest()[:32]
        title = " ".join(p for p in (order.company_id.name, order.pan_title) if p)
        if not end or end <= start:
            end = start + timedelta(hours=1)
        lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Pantalytics//Field Service//EN",
            f"METHOD:{'CANCEL' if cancelled else 'PUBLISH'}",
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"SEQUENCE:{int(now.replace(tzinfo=UTC).timestamp()) // 60}",
            f"DTSTAMP:{now.strftime(stamp)}",
            f"DTSTART:{start.strftime(stamp)}",
            f"DTEND:{end.strftime(stamp)}",
            f"STATUS:{'CANCELLED' if cancelled else 'CONFIRMED'}",
            f"SUMMARY:{ics_text(title)}",
            f"DESCRIPTION:{ics_text(self._get_report_base_filename())}",
            f"LOCATION:{ics_text(order.with_env(self.env).sudo().pan_address)}",
            "END:VEVENT",
            "END:VCALENDAR",
        ]
        return "".join(f"{ics_fold(line)}\r\n" for line in lines).encode()

    # On my way

    def pan_action_on_my_way(self):
        self.ensure_one()
        self.check_access("write")
        self._pan_check_on_order()
        self._pan_check_open()
        if not self._pan_way_to_tell()[0]:
            return self._pan_say(self._pan_cannot_reach())
        return self._pan_open_finish(self.env._("On my way"), on_my_way=True)

    def _pan_way_to_tell(self):
        """A text message when this Odoo sends those, or else a mail. Never both: the
        same news twice."""
        for person in self._pan_people():
            if self._pan_texts() and person._phone_format(number=person.phone):
                return "sms", person
            if person.email_normalized:
                return "email", person
        return None, self.env["res.partner"]

    @api.model
    def _pan_texts(self):
        """Community's sms, when it is installed."""
        return "sms.sms" in self.env

    def _pan_tell_on_my_way(self, minutes):
        self.ensure_one()
        self.check_access("write")
        self._pan_check_on_order()
        self._pan_check_open()
        way, partner = self._pan_way_to_tell()
        if not way:
            return self._pan_say(self._pan_cannot_reach())
        reader = self._pan_reader(partner)
        at = fields.Datetime.now() + timedelta(minutes=minutes)
        at += (datetime.min - at) % timedelta(minutes=5)
        time = format_time(reader.env, at, tz=self._pan_site_tz(), time_format="short")
        me = self.env.user.name
        if way == "sms":
            body = reader.env._(
                "%(company)s: %(technician)s is on the way and expects to be there at %(time)s.",
                company=self.company_id.name,
                technician=me,
                time=time,
            )
            # In the queue: the technician does not wait for the provider.
            reader._message_sms(
                body,
                partner_ids=partner.ids,
                sms_pid_to_number={partner.id: partner.phone},
                put_in_queue=True,
            )
        else:
            self._pan_mail_customer(
                "mail_template_on_my_way", partner, pan_time=time, pan_technician=me
            )
        return self._pan_say(
            self.env._("Sent to %s.", partner.display_name), kind="success"
        )

    # To whom, and how

    def _pan_people(self):
        """Who is there, and then the customer."""
        self.ensure_one()
        location = self.sudo().location_id
        return location.contact_id | location.owner_id

    def _pan_who_to_mail(self):
        return self._pan_people().filtered("email_normalized")[:1]

    def _pan_cannot_reach(self, way=None):
        if way != "email" and self._pan_texts():
            return self.env._("The customer has no phone number or email address.")
        return self.env._("The customer has no email address.")

    def _pan_reader(self, partner):
        lang = languages.reads(self.env, partner, self.company_id)
        return self.with_context(lang=lang)

    def _pan_mail_customer(self, name, partner, link=False, attachments=(), **words):
        """Post a mail template on the order, to this contact alone. The link goes in
        the mail and not on the order, where colleagues read it."""
        self.ensure_one()
        template = self.env.ref(f"pan_field_service.{name}", raise_if_not_found=False)
        if not template:
            raise UserError(
                self.env._("The email template for this was deleted. Nothing was sent.")
            )
        reader = self._pan_reader(partner)
        lang = reader.env.lang
        template = template.sudo().with_context(lang=lang, **words)
        subject, body = (
            template._render_field(field, self.ids, set_lang=lang, **options)[self.id]
            for field, options in (
                ("subject", {}),
                ("body_html", {"options": {"post_process": True}}),
            )
        )
        if link:
            button = {
                "url": self._pan_portal_link(lang),
                "title": reader.env._("View and sign"),
            }
            reader = reader.with_context(pan_customer_button=(partner.id, button))
        reader = reader.with_context(pan_to_customer=True)
        return reader.message_post(
            body=Markup(body),
            subject=subject,
            partner_ids=partner.ids,
            attachments=list(attachments),
            message_type="comment",
            subtype_xmlid="mail.mt_note",
            email_layout_xmlid="mail.mail_notification_layout",
        )

    def _notify_by_email_prepare_rendering_context(self, message, msg_vals=False, **kw):
        """A note, so that no follower gets it. The customer reads no "Internal communication" above it."""
        values = super()._notify_by_email_prepare_rendering_context(
            message, msg_vals=msg_vals, **kw
        )
        if self.env.context.get("pan_to_customer"):
            values["subtype"] = self.env["mail.message.subtype"]
        return values

    def _notify_get_recipients_groups(self, message, model_description, msg_vals=False):
        groups = super()._notify_get_recipients_groups(
            message, model_description, msg_vals=msg_vals
        )
        customer, button = self.env.context.get("pan_customer_button") or (None, None)
        if not customer or not self:
            return groups
        mine = {"active": True, "button_access": button, "has_button_access": True}
        return [("pan_customer", lambda p: p["id"] == customer, mine), *groups]


def ics_text(text):
    text = (text or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return "\\n".join(text.splitlines())


def ics_fold(line):
    """At most 75 bytes a line, and no letter cut in two."""
    lines, size = [""], 0
    for letter in line:
        size += len(letter.encode())
        if size > 74:
            lines.append("")
            size = len(letter.encode())
        lines[-1] += letter
    return "\r\n ".join(lines)
