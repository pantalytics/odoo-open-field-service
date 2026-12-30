# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_compare, html2plaintext

OFFICE = "fieldservice.group_fsm_dispatcher"
# Whose order it is and who pays for it.
OF_THE_OFFICE = {
    "company_id",
    "location_id",
    "pan_customer_id",
    "project_id",
    "sale_id",
    "sale_line_id",
    "ticket_id",
}
# When, and who: the customer hears of it.
PLANNING = {
    "request_early",
    "scheduled_date_start",
    "scheduled_date_end",
    "scheduled_duration",
    "person_id",
    "person_ids",
    "team_id",
}
# What the customer reads on the report they sign.
SIGNED = {
    "pan_title",
    "description",
    "location_id",
    "resolution",
    "date_start",
    "date_end",
    "pan_duration",
    "pan_material_ids",
    "pan_photo_ids",
    "signed_on",
}


class FSMOrder(models.Model):
    """What the customer signed stays what they signed.

    Signed and still open: nobody changes it while the signature stands.
    Taking the signature off is one click, and logged. Signed and closed:
    the office corrects, a technician changes nothing. On a Done order every
    correction leaves a note with the old and the new value.
    """

    _inherit = "fsm.order"

    def write(self, vals):
        vals = self._pan_check_sign_off(vals)
        if vals.get("signature"):
            self._pan_stop_before_signing()
        last = {"signature", "signed_by", "signed_on", "stage_id"}
        if vals.get("signature") and set(vals) - last:
            # Notes and materials saved together with the signature are under it.
            super().write({name: vals[name] for name in vals if name not in last})
            vals = {name: vals[name] for name in vals if name in last}
        if vals.get("signature"):
            self._pan_check_filled_in()
        if "signature" in vals and not vals["signature"]:
            self._pan_note_signature_removed()
            vals = {**vals, "signed_by": False}
        before = [(order, order._pan_noted_values(vals)) for order in self]
        res = super().write(vals)
        for order, old in before:
            new = order._pan_noted_values(vals) if old else {}
            order._pan_note_changes(
                [(name, old[name], new.get(name, "")) for name in old]
            )
        return res

    @api.model
    def _pan_signed_fields(self):
        """What a signature covers. Another module adds what it puts on the report."""
        return SIGNED

    @api.model
    def _pan_planning_fields(self):
        """What only the office plans. Another module adds its own."""
        return PLANNING

    def _pan_check_filled_in(self):
        """For another module: what has to be there before the customer signs, and
        before Finish."""

    def _pan_is_signed(self):
        """By the moment as well: the picture alone could get lost."""
        self.ensure_one()
        order = self.sudo()
        return bool(order.signature or order.signed_on)

    def _pan_signer(self):
        self.ensure_one()
        return (self.signed_by or "").strip()

    def _pan_stop_before_signing(self):
        """The customer signs for the time: nobody's clock runs on after it."""
        for order in self:
            clocks = order.sudo().pan_clock_ids
            own = clocks.filtered(lambda c: c.user_id == self.env.user)
            if own and not self.env.su and own._pan_is_forgotten():
                raise UserError(
                    self.env._(
                        "Your clock on %s ran on after the work. Press Stop and fill in when you stopped, then let the customer sign.",
                        order.name,
                    )
                )
            clocks._pan_tell_it_stopped("signed")
            order._pan_stop_clocks(clocks)

    def pan_action_sign(self):
        """Stop the clocks, so that the time to sign for is there to read."""
        self.ensure_one()
        self.check_access("write")
        self._pan_check_open()
        self._pan_check_not_signed_off()
        self._pan_check_filled_in()
        clocks = self.sudo().pan_clock_ids
        own = clocks.filtered(lambda c: c.user_id == self.env.user)
        if own and own._pan_is_forgotten():
            return self._pan_open_finish(self.env._("Stop"), sign=True)
        self._pan_stop_before_signing()
        return True

    def pan_action_sign_office(self):
        """OCA's dialog to sign, after the clocks."""
        self.ensure_one()
        if self.is_closed and self._pan_is_signed():
            self._pan_raise_signed()
        if not self.is_closed:
            asked = self.pan_action_sign()
            if asked is not True:
                return asked
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "fieldservice.fsm_order_sign_wizard_action"
        )
        return {**action, "context": {"active_id": self.id}}

    def _pan_raise_signed(self):
        raise UserError(self.env._("%s is signed already.", self.name))

    def _pan_technician_only(self):
        """Whether the user has no more right on work orders than Technician."""
        return not self.env.su and not self.env.user.has_group(
            "fieldservice.group_fsm_user_own"
        )

    def _pan_check_may_set_stage(self):
        if self._pan_technician_only():
            raise AccessError(
                self.env._("A technician moves a work order with Start and Finish.")
            )

    def _pan_check_sign_off(self, vals):
        """Refuse what may not be written, and return what is left."""
        if self.env.su:
            return vals
        if "invoice_lines" in vals:
            self._pan_check_invoicing()
        if "stage_id" in vals:
            self._pan_check_may_set_stage()
        if OF_THE_OFFICE & set(vals) and self._pan_technician_only():
            raise AccessError(
                self.env._("Ask the office to change whose work order this is.")
            )
        planned = self._pan_planning_fields() & set(vals)
        if planned and self._pan_technician_only() and not self._pan_follows_sale(vals):
            raise AccessError(self.env._("Only a planner changes the planning."))
        if not self.env.user.has_group(OFFICE):
            if "pan_unsigned_reason" in vals or (
                "signed_on" in vals and "signature" not in vals
            ):
                raise AccessError(
                    self.env._("Signing and Finish fill in how an order was signed.")
                )
            # The moment they sign, not one that somebody sends.
            vals = {name: vals[name] for name in vals if name != "signed_on"}
        removed = "signature" in vals and not vals["signature"]
        for order in self.sudo().filtered(lambda o: o._pan_is_signed()):
            if order.is_closed:
                if vals.get("signature"):
                    order._pan_raise_signed()
                order.with_env(self.env)._pan_check_not_signed_off()
            elif not removed and (
                vals.get("signature")
                or self._pan_signed_fields() & set(vals)
                # Signed first, and the name typed after it.
                or (
                    order._pan_signer()
                    and vals.get("signed_by", order.signed_by) != order.signed_by
                )
            ):
                order.with_env(self.env)._pan_check_not_signed_off()
        return vals

    def _pan_follows_sale(self, vals):
        """OCA moves the visit along with the delivery date of its sales order, as the user
        who changed that date."""
        if set(vals) != {"scheduled_date_start"} or "sale_id" not in self._fields:
            return False
        moment = fields.Datetime.to_datetime(vals["scheduled_date_start"])
        sales = self.sale_id
        return (
            all(order.sale_id for order in self)
            and sales.has_access("write")
            and all(
                moment == (sale.commitment_date or sale.expected_date) for sale in sales
            )
        )

    def _pan_check_not_signed_off(self, office=False):
        """Also for what hangs on the order: a tab that was still open, a
        photo, a material, a timesheet line."""
        if self.env.su:
            return
        office = office or self.env.user.has_group(OFFICE)
        for order in self.sudo().filtered(lambda o: o._pan_is_signed()):
            if not order.is_closed:
                raise UserError(
                    self.env._(
                        "The customer signed %s. Remove the signature first, and let them sign again.",
                        order.name,
                    )
                )
            if not office:
                raise UserError(
                    self.env._(
                        "The customer signed %s. Ask the office to change it.",
                        order.name,
                    )
                )

    def pan_action_remove_signature(self):
        self.check_access("write")
        for order in self:
            order._pan_check_open()
            if order._pan_is_signed():
                order.write({"signature": False})
        return True

    def _pan_note_signature_removed(self):
        for order in self.sudo().filtered(lambda o: o._pan_is_signed()):
            order._pan_note(
                self.env._(
                    "%(user)s removed the signature of %(signer)s, signed on %(when)s.",
                    user=self.env.user.name,
                    signer=order.signed_by or self.env._("the customer"),
                    when=order._pan_format(order.signed_on),
                )
            )

    # Corrections on a Done order

    def _pan_is_done(self):
        self.ensure_one()
        return self.is_closed and self.stage_id.is_invoiceable

    def _pan_noted_values(self, vals):
        """What a note tells of, as a person reads it."""
        order = self.sudo()
        if not order._pan_is_done():
            return {}
        values = {}
        if "resolution" in vals:
            text = html2plaintext(order.resolution or "").strip()
            values[self.env._("What was done")] = text
        if "signed_by" in vals:
            values[self.env._("Signed by")] = order.signed_by or ""
        # Otherwise the time is still to be put on its timesheet line.
        if "pan_duration" in vals and self.env.su and self.env.context.get("pan_clock"):
            values[self.env._("Time worked")] = order._pan_hours_text()
        return values

    def _pan_hours_text(self):
        minutes = round(self.pan_duration * 60)
        return f"{minutes // 60:02d}:{minutes % 60:02d}"

    def _pan_note_changes(self, changes, always=False):
        """``changes``: label, old and new value. Only of a Done order, or ``always``."""
        order = self.sudo()
        changes = [change for change in changes if change[1] != change[2]]
        if not changes or not order.exists():
            return
        if not always and not order._pan_is_done():
            return
        nothing = self.env._("nothing")
        lines = [
            Markup("<li>%s: %s &#8594; %s</li>")
            % (label, old or nothing, new or nothing)
            for label, old, new in changes
        ]
        order._pan_note(Markup("<ul>%s</ul>") % Markup("").join(lines))

    def _pan_note(self, body):
        self.sudo().message_post(body=body, subtype_xmlid="mail.mt_note")

    # The board of a technician is to look at

    @api.model
    def _get_view_cache_key(self, view_id=None, view_type="form", **options):
        key = super()._get_view_cache_key(view_id, view_type, **options)
        return (*key, self._pan_technician_only())

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == "kanban" and self._pan_technician_only():
            arch.set("records_draggable", "0")
        return arch, view


def quantity_text(quantity):
    """2 and 1.5, not 2.0."""
    whole = not float_compare(quantity, round(quantity), precision_digits=6)
    return str(round(quantity)) if whole else f"{quantity:g}"
