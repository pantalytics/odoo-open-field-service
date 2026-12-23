# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.tests import new_test_user

from .common import FieldServiceCase


class TestLocations(FieldServiceCase):
    """A work order for a customer nobody made a service location for."""

    def test_new_work_order_from_a_contact(self):
        planner = new_test_user(
            self.env,
            login="planner",
            groups="fieldservice.group_fsm_dispatcher",
        )
        self.assertFalse(self.env["res.partner"].with_user(planner).has_access("write"))
        site = self.env["res.partner"].create(
            {
                "name": "Workshop",
                "type": "delivery",
                "parent_id": self.customer.id,
                "city": "Utrecht",
            }
        )
        action = site.with_user(planner).pan_action_new_work_order()
        location = self.env["fsm.location"].browse(
            action["context"]["default_location_id"]
        )
        self.assertEqual(location.partner_id, site)
        self.assertEqual(location.owner_id, self.customer)
        self.assertEqual(location.city, "Utrecht")
        self.assertEqual(site.type, "delivery", "the contact stays what it was")
        again = site.with_user(planner).pan_action_new_work_order()
        self.assertEqual(again["context"], action["context"])

    def test_the_contacts_own_site_goes_before_one_it_owns(self):
        """A customer with several sites: never one of them picked in silence."""
        self.env["fsm.location"].create(
            {"name": "Second site", "owner_id": self.customer.id}
        )
        location = self.env["fsm.location"]._pan_for_partner(self.customer)
        self.assertEqual(location.partner_id, self.customer)

    def test_known_location_is_used(self):
        action = self.customer.pan_action_new_work_order()
        self.assertEqual(action["context"]["default_location_id"], self.location.id)
