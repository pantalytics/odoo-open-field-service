# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, tagged

from .common import WorkOrderCase, at


@tagged("post_install", "-at_install")
class TestOrderMoves(WorkOrderCase):
    """The office plans in Field Service: the booking follows, and tells the customer."""

    def setUp(self):
        super().setUp()
        self.env.company.pan_mail_appointment = True
        self.booking = self._online(who=self.ann)
        self.order = self.booking.work_order_id.with_user(self.pia)
        self._mark()

    def _plan(self, start, **vals):
        self.order.write(
            {
                "scheduled_date_start": start,
                "scheduled_date_end": start.replace(hour=start.hour + 1),
                **vals,
            }
        )
        self.env.flush_all()

    def test_moved(self):
        self._plan(at(3, 13))
        self.assertEqual(self.booking.start, at(3, 13))
        self.assertEqual(self.booking.stop, at(3, 14))
        self.assertEqual(self.booking.event_id.start, at(3, 13))
        mail = self._mails(self.customer)
        self.assertEqual(len(mail), 1, "One mail, that of the booking")
        self.assertIn(self.booking.token, str(mail.body))
        self.assertFalse(self.order.pan_appointment_news)
        self.assertFalse(self._activities(self.order))
        self._mark()
        self._plan(at(3, 13))
        self.assertFalse(self._mails(self.customer))

    def test_moved_on_the_form(self):
        with Form(self.order) as form:
            form.scheduled_date_start = at(3, 9)
        self.assertEqual(self.booking.start, at(3, 9))
        self.assertEqual(self.booking.stop, at(3, 10))
        self.assertEqual(len(self._mails(self.customer)), 1)

    def test_to_another_worker(self):
        self._plan(at(3, 9), person_id=self.bob_worker.id)
        self.assertEqual(self.booking.user_id, self.bob)
        self.assertEqual(len(self._mails(self.customer)), 1)
        self.assertEqual(len(self._mails(self.bob.partner_id)), 1)
        self.assertEqual(self.order.person_id, self.bob_worker)

    def test_no_worker_yet(self):
        """The booking keeps its colleague: the customer still has an appointment."""
        self.order.person_id = False
        self.assertEqual(self.booking.user_id, self.ann)
        self.assertFalse(self._mails(self.customer))

    def test_without_a_time(self):
        self.order.write({"scheduled_date_start": False, "scheduled_date_end": False})
        self.assertEqual(self.booking.start, at(2, 8))
        self.assertIn("The customer has an appointment", self.order.pan_plan_warning)
        self.assertFalse(self._mails(self.customer))
        self._plan(at(2, 8))
        self.assertNotIn("appointment", self.order.pan_plan_warning or "")

    def test_on_another_appointment(self):
        self._online(start=at(3, 9), who=self.ann)
        self._mark()
        with self.assertRaises(UserError), self.cr.savepoint():
            self._plan(at(3, 9))
        self.assertEqual(self.booking.start, at(2, 8))

    def test_cancelled(self):
        self.order.action_cancel()
        self.assertEqual(self.booking.state, "cancelled")
        self.assertEqual(len(self._mails(self.customer)), 1)
        self.assertFalse(self.order.pan_appointment_news)
        self.assertFalse(self._activities(self.order))

    def test_done_before_its_time(self):
        self.order.sudo().with_context(bypass_order_completed_stage=True).write(
            {"stage_id": self.env.ref("fieldservice.fsm_stage_completed").id}
        )
        self.assertEqual(self.booking.state, "attended")
        self.assertFalse(self._mails(self.customer))

    def test_a_second_visit_is_of_field_service(self):
        """The visit was: what the office plans now, Field Service tells."""
        self.order.sudo().date_start = at(1, 8)
        self._plan(at(5, 9))
        self.assertEqual(self.booking.start, at(2, 8))
        self.assertEqual(len(self._mails(self.customer)), 1)

    def test_a_technician(self):
        """The office plans, also when it is their own order."""
        mine = self.order.with_user(self.ann)
        self.assertTrue(mine.has_access("write"))
        start = self.booking.start
        with self.assertRaises(AccessError), self.cr.savepoint():
            mine.write({"scheduled_date_start": at(3, 9)})
        self.assertEqual(self.booking.start, start)
        self.assertFalse(self._mails(self.customer))

    def test_new_on_the_form(self):
        """The office presses New, and has no order yet."""
        form = Form(self.env["fsm.order"].with_user(self.pia))
        form.location_id = self.order.location_id
        self.assertFalse(form.save().pan_booking_ids)

    def test_not_deleted_under_an_appointment(self):
        """The customer would wait for nobody. After cancelling it goes."""
        new = self.env.ref("fieldservice.fsm_stage_new")
        self.order.stage_id = new
        with self.assertRaisesRegex(UserError, "Cancel"), self.cr.savepoint():
            self.order.unlink()
        self.booking._cancel()
        self.order.stage_id = new
        self.order.unlink()
        self.assertFalse(self.order.exists())
