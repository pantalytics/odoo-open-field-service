# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging

from odoo.exceptions import UserError

from .common import FieldServiceCase

_logger = logging.getLogger(__name__)
ACTION = "pan_field_service.action_helpdesk_ticket_create_work_order"


class TestHelpdeskSeam(FieldServiceCase):
    """With a helpdesk installed a ticket gets Create work order; without
    one nothing changes. CI runs both."""

    def test_seam(self):
        Ticket = self.env.get("helpdesk.ticket")
        action = self.env.ref(ACTION, raise_if_not_found=False)
        _logger.info(
            "pan_field_service branch: helpdesk %s", "off" if Ticket is None else "on"
        )
        if Ticket is None:
            self.assertFalse(action)
            self.assertFalse(self.env["fsm.order"]._pan_sync_helpdesk_action())
            return
        self.assertTrue(action)
        self.assertEqual(action.binding_model_id.model, "helpdesk.ticket")
        # Asked again, the action is not made twice.
        self.assertEqual(self.env["fsm.order"]._pan_sync_helpdesk_action(), action)

        # Deleted, it stays away.
        copy = action.copy()
        action.unlink()
        self.assertFalse(self.env["fsm.order"]._pan_sync_helpdesk_action())
        action = copy

        ticket = Ticket.create(
            {
                "name": "Pump leaks",
                "description": "<p>Water under the pump.</p>",
                "partner_id": self.customer.id,
            }
        )
        result = action.with_context(
            active_model="helpdesk.ticket", active_id=ticket.id, active_ids=ticket.ids
        ).run()
        order = self.env["fsm.order"].browse(result["res_id"])
        self.assertEqual(order.location_id, self.location)
        self.assertEqual(order.pan_title, "Pump leaks")
        self.assertIn("Water under the pump", order.description)
        self.assertEqual(
            (order.pan_source_model, order.pan_source_id),
            ("helpdesk.ticket", ticket.id),
        )
        self.assertIn(order.name, ticket.message_ids[:1].body)

        # A customer without a service location gets one.
        customer = self.env["res.partner"].create({"name": "No Location"})
        ticket = ticket.copy({"partner_id": customer.id})
        result = self.env["fsm.order"].pan_create_from_tickets(ticket)
        order = self.env["fsm.order"].browse(result["res_id"])
        self.assertEqual(order.location_id.partner_id, ticket.partner_id)
        ticket = ticket.copy({"partner_id": False})
        with self.assertRaisesRegex(UserError, "Set the customer"):
            self.env["fsm.order"].pan_create_from_tickets(ticket)
