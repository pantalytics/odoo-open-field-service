# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models
from odoo.exceptions import AccessError


class FSMLocation(models.Model):
    _inherit = "fsm.location"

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
        return super().write(vals)

    @api.model
    def _pan_for_partner(self, partner):
        """The service location of a contact, made the first time it is needed.

        The location is the contact itself, so its address stays in one place.
        OCA turns the contact's type into Location; a customer keeps the type it
        had, or its delivery and invoice addresses would no longer be found.
        """
        location = self.search([("partner_id", "=", partner.id)], limit=1)
        if location:
            return location
        # Their only site is where the work is; of several nobody can tell.
        owned = self.search([("owner_id", "=", partner.id)], limit=2)
        if len(owned) == 1:
            return owned
        kind = partner.type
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
        if partner.type != kind:
            partner.sudo().type = kind
        return location.with_env(self.env)
