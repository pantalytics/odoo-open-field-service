# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain


class FSMLocation(models.Model):
    _inherit = "fsm.location"

    @api.model_create_multi
    def create(self, vals_list):
        """At a contact that exists. OCA writes the name and address of the location
        over those of that contact. Its type becomes Location too, and then its delivery
        and invoice addresses are no longer found."""
        vals_list, at = [dict(vals) for vals in vals_list], {}
        for index, vals in enumerate(vals_list):
            partner = self.env["res.partner"].browse(vals.get("partner_id") or [])
            if not partner:
                continue
            own = self._pan_differs(partner, vals)
            at[index] = partner, partner.type, own
            if own:
                vals.update(self._pan_own_contact(partner, vals), partner_id=False)
        locations = super().create(vals_list)
        for index, (partner, kind, own) in at.items():
            if own:
                locations[index].partner_id.sudo().parent_id = partner
            elif partner.type != kind:
                partner.sudo().type = kind
        return locations

    def _pan_differs(self, partner, vals):
        """Would these values replace something the contact has already?"""
        for name in ("name", "phone", "email", *partner._address_fields()):
            field, value = partner._fields[name], vals.get(name)
            now = field.convert_to_write(partner[name], partner)
            if value and now and value != now:
                return True
        return False

    def _pan_own_contact(self, partner, vals):
        """What a location of its own takes from the contact it was asked for."""
        values = {
            "name": vals.get("name") or partner.name,
            "owner_id": vals.get("owner_id") or partner.commercial_partner_id.id,
        }
        address = partner._address_fields()
        if not any(vals.get(name) for name in address):
            for name in address:
                field = partner._fields[name]
                values[name] = field.convert_to_write(partner[name], partner)
        return values

    def write(self, vals):
        """The owner gets the report and the invoice."""
        office = "fieldservice.group_fsm_dispatcher"
        if (
            any(
                loc.owner_id.id != vals.get("owner_id", loc.owner_id.id) for loc in self
            )
            and not self.env.su
            and not self.env.user.has_group(office)
        ):
            raise AccessError(
                self.env._("Only a dispatcher can give a location to another customer.")
            )
        partner = self.env["res.partner"].browse(vals.get("partner_id") or [])
        if (
            partner
            and self.partner_id.parent_id == partner
            and self._pan_differs(partner, vals)
        ):
            # The same import again: it has a contact of its own under this one.
            vals = {name: vals[name] for name in vals if name != "partner_id"}
        res = True
        if vals.get("name"):
            if vals.get("partner_id"):
                res = super().write({"partner_id": vals["partner_id"]})
                vals = {name: vals[name] for name in vals if name != "partner_id"}
            for location in self:
                if location.partner_id.name != vals["name"]:
                    location._pan_leave_customer()
        return super().write(vals) and res

    def _pan_leave_customer(self):
        """Another name for a location that is the customer itself: it gets a contact
        of its own under the customer, as a new one does. An address, or a contact made
        for the location, is only that and takes the name."""
        customer = self.partner_id
        if customer.type != "contact" and not customer.is_company:
            return
        self.check_access("write")
        values = self._pan_own_contact(customer, {})
        values.pop("owner_id")
        for name in ("partner_latitude", "partner_longitude", "pan_geo_state"):
            values[name] = customer[name]
        own = customer.sudo().with_context(creating_fsm_location=True)
        self.sudo().partner_id = own.create(
            {**values, "type": "fsm_location", "fsm_location": True}
        )
        self.partner_id.sudo().parent_id = customer
        if not customer.sudo().fsm_location_ids:
            customer.sudo().fsm_location = False

    @api.model
    def _pan_of_customer(self, customer):
        """Where the work for a customer can be. A contact with an address of
        its own is one place; a person works for the company."""
        own = self.search([("partner_id", "=", customer.id)])
        company = customer.commercial_partner_id
        if customer != company and (own or customer.type != "contact"):
            return own
        return self.search(
            [
                "|",
                ("partner_id", "child_of", company.id),
                ("owner_id", "child_of", company.id),
            ]
        )

    @api.model
    def _pan_for_customer(self, customer):
        """The one location of a customer, made when there is none. Of several
        the planner chooses."""
        locations = self._pan_of_customer(customer)
        if len(locations) > 1:
            raise UserError(
                self.env._(
                    "%s has several locations. Choose one.", customer.display_name
                )
            )
        if locations:
            return locations
        if customer.type == "contact":
            customer = customer.commercial_partner_id
        return self._pan_for_partner(customer)

    @api.model
    def _pan_for_partner(self, partner):
        """The service location of a contact, made the first time it is needed.

        The location is the contact itself, so its address stays in one place."""
        location = self.search([("partner_id", "=", partner.id)], limit=1)
        if location:
            return location
        # Their only site is where the work is; of several nobody can tell.
        mine = Domain(partner._check_company_domain(self.env.companies))
        owned = self.search(Domain("owner_id", "=", partner.id) & mine, limit=2)
        if len(owned) == 1:
            return owned
        # OCA marks the contact as a location, which takes a right on contacts
        # that somebody who plans does not need for it.
        self.check_access("create")
        location = self.sudo().create(
            {
                "partner_id": partner.id,
                "owner_id": partner.commercial_partner_id.id,
                "contact_id": partner.id,
            }
        )
        return location.with_env(self.env)
