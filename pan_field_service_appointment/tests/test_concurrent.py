# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo.addons.pan_appointments.tests import test_concurrent
from odoo.exceptions import UserError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestConcurrentOrders(test_concurrent.TestConcurrent):
    """Two at the same moment, each in a transaction of their own."""

    def setUp(self):
        super().setUp()
        with self.transaction() as env:
            kinds = env["pan.appointment.type"].browse([self.person, self.two])
            kinds.write({"create_work_order": True})
            partners = kinds.user_ids.partner_id
            env["fsm.person"].create([{"partner_id": p.id} for p in partners])

    def clean(self):
        with self.transaction() as env:
            self.orders(env).with_context(tracking_disable=True).write(
                {"stage_id": env["fsm.order"]._default_stage_id().id}
            )
            env["pan.appointment.booking"].search(
                [("work_order_id", "in", self.orders(env).ids)]
            ).with_context(pan_appointment_import=True).state = "cancelled"
            self.orders(env).unlink()
            env["fsm.person"].search([("name", "like", self.name)]).unlink()
            env["fsm.location"].search([("name", "like", self.name)]).unlink()
        super().clean()

    def orders(self, env):
        return env["fsm.order"].search([("location_id.name", "like", self.name)])

    def test_confirmed_twice(self):
        """Two colleagues press Confirm: one order."""
        with self.transaction() as env:
            env["pan.appointment.type"].browse(self.person).auto_confirm = False
            booking_id = self.book(self.person)(env)

        def confirm(env):
            env["pan.appointment.booking"].browse(booking_id).action_confirm()
            return 1

        self.assertEqual(self.together(confirm, confirm), [1, 1])
        with self.transaction() as env:
            self.assertEqual(len(self.orders(env)), 1)

    def test_made_by_hand_twice(self):
        with self.transaction() as env:
            env["pan.appointment.type"].browse(self.person).create_work_order = False
            booking_id = self.book(self.person)(env)

        def make(env):
            booking = env["pan.appointment.booking"].browse(booking_id)
            return booking.action_create_work_order()["res_id"]

        first, second = self.together(make, make)
        self.assertEqual(first, second)
        with self.transaction() as env:
            self.assertEqual(self.orders(env).ids, [first])

    def test_the_office_plans_while_a_customer_books(self):
        """Never both: who comes second sees the other. Another customer, or their contact
        would be what keeps the two apart."""
        with self.transaction() as env:
            other = env["res.partner"].create({"name": f"{self.name} other"})
            location_id = env["fsm.location"]._pan_for_partner(other).id

        def plan(env):
            worker = env["pan.appointment.type"].browse(self.person).user_ids
            order = env["fsm.order"].create(
                {
                    "location_id": location_id,
                    "person_id": env["fsm.person"]
                    .search([("partner_id", "=", worker.partner_id.id)])
                    .id,
                    "scheduled_date_start": self.start,
                    "scheduled_date_end": self.start + timedelta(hours=1),
                }
            )
            if order._pan_double_booked():
                raise UserError("The office sees it")
            return order.id

        results = self.together(self.book(self.person), plan)
        self.assertEqual(sum(isinstance(r, int) for r in results), 1, results)
        refused = [r for r in results if not isinstance(r, int)]
        self.assertIsInstance(refused[0], UserError, "Refused, not broken")
