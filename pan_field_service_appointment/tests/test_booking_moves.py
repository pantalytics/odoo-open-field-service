# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.tests import tagged

from .common import WorkOrderCase, at


@tagged("post_install", "-at_install")
class TestBookingMoves(WorkOrderCase):
    """What happens to the booking happens to the order."""

    def setUp(self):
        super().setUp()
        self.env.company.pan_mail_appointment = True
        self.booking = self._online(who=self.ann)
        self.order = self.booking.work_order_id
        self.cancelled = self.env.ref("fieldservice.fsm_stage_cancelled")
        self._mark()

    def test_moved_by_the_customer(self):
        self.booking._move_online(at(3, 9), self.ann)
        self.assertEqual(self.order.scheduled_date_start, at(3, 9))
        self.assertEqual(self.order.scheduled_date_end, at(3, 10))
        self.assertEqual(len(self._mails(self.customer)), 1)
        self.assertFalse(self._activities(self.order))

    def test_moved_to_a_colleague(self):
        self._move(self.booking, at(3, 9))
        self.booking.with_user(self.pia).user_id = self.bob
        self.assertEqual(self.order.person_id, self.bob_worker)
        self.assertEqual(self.order.scheduled_date_start, at(3, 9))

    def test_a_worker_the_office_chose_stays(self):
        self.order.person_id = self.bob_worker
        self._move(self.booking, at(3, 9))
        self.assertEqual(self.order.person_id, self.bob_worker)
        self.assertEqual(self.order.scheduled_date_start, at(3, 9))

    def test_cancelled(self):
        self.booking._cancel()
        self.assertEqual(self.order.stage_id, self.cancelled)
        self.assertEqual(len(self._mails(self.customer)), 1)
        self.assertFalse(self._activities(self.order))

    def test_booked_again(self):
        self.booking._cancel()
        self.booking.with_user(self.pia).write({"state": "booked"})
        self.assertEqual(self.booking.work_order_id, self.order)
        self.assertFalse(self.order.is_closed)
        self.assertEqual(self.order.scheduled_date_start, self.booking.start)
        self.assertEqual(self.order.person_id, self.ann_worker)

    def test_started_is_for_the_office(self):
        self.order.date_start = at(1, 8)
        self._move(self.booking, at(3, 9))
        self.assertEqual(self.order.scheduled_date_start, at(2, 8))
        activity = self._activities(self.order)
        self.assertEqual(activity.user_id, self.pia)
        self.assertEqual(activity.summary, "Appointment changed")
        self.booking._cancel()
        self.assertFalse(self.order.is_closed)
        self.assertEqual(
            self._activities(self.order).mapped("summary"),
            ["Appointment changed", "Appointment cancelled"],
        )

    def test_signed_is_for_the_office(self):
        self.order.write({"signed_by": "Carla", "signed_on": at(1, 8)})
        self.booking._cancel()
        self.assertNotEqual(self.order.stage_id, self.cancelled)
        self.assertEqual(self._activities(self.order).summary, "Appointment cancelled")

    def test_attended_leaves_the_order(self):
        stage = self.order.stage_id
        self.booking.write({"state": "attended"})
        self.assertEqual(self.order.stage_id, stage)

    def test_another_customer(self):
        self.booking.with_user(self.pia).write(
            {
                "partner_id": self.other.id,
                "email": self.other.email,
                "contact_name": self.other.name,
            }
        )
        self.assertEqual(self.order.location_id.partner_id, self.other)

    def test_a_request_after_a_move(self):
        """The time is held for the customer: the order is there too, and goes when it is refused."""
        self.kind.auto_confirm = False
        self.booking._move_online(at(3, 9), self.ann)
        self.assertEqual(self.booking.state, "request")
        self.assertEqual(self.order.scheduled_date_start, at(3, 9))
        self.booking._cancel()
        self.assertEqual(self.order.stage_id, self.cancelled)

    def test_the_import_of_a_change(self):
        self.booking.with_context(pan_appointment_import=True).write(
            {"start": at(3, 9), "stop": at(3, 10)}
        )
        self.assertEqual(self.order.scheduled_date_start, at(2, 8))
        self.assertFalse(self._mails())
