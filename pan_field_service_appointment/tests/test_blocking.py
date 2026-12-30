# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import WorkOrderCase, at


@tagged("post_install", "-at_install")
class TestBlocking(WorkOrderCase):
    """Who is on a work order cannot be booked online."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.kind.user_ids = cls.ann

    def _order(self, start=None, stop=None, person=None, **vals):
        start = start or at(2, 8)
        return self.env["fsm.order"].create(
            {
                "location_id": self.env["fsm.location"]._pan_for_partner(self.other).id,
                "person_id": (person or self.ann_worker).id,
                "scheduled_date_start": start,
                "scheduled_date_end": stop or start.replace(hour=start.hour + 1),
                **vals,
            }
        )

    def test_an_order_takes_its_time(self):
        self.assertEqual(self._starts(), ["02 09:00", "02 10:00", "02 11:00"])
        order = self._order()
        self.assertEqual(self._starts(), ["02 10:00", "02 11:00"])
        with self.assertRaises(UserError), self.cr.savepoint():
            self._online()
        order.action_cancel()
        self.assertEqual(self._starts(), ["02 09:00", "02 10:00", "02 11:00"])

    def test_as_one_of_the_workers(self):
        self._order(person=self.bob_worker, person_ids=[(4, self.ann_worker.id)])
        self.assertEqual(self._starts(), ["02 10:00", "02 11:00"])

    def test_without_an_end(self):
        order = self._order()
        order.scheduled_duration = 0
        self.assertEqual(order.scheduled_date_end, order.scheduled_date_start)
        self.assertEqual(self._starts(), ["02 10:00", "02 11:00"])

    def test_its_own_order_is_not_in_the_way(self):
        booking = self._online()
        self.assertEqual(self._starts(), ["02 10:00", "02 11:00"])
        self.assertFalse(booking.warning)
        free = self._starts(booking=booking)
        self.assertEqual(free, ["02 09:00", "02 10:00", "02 11:00"])
        booking._move_online(at(2, 9), self.ann)
        self.assertEqual(booking.work_order_id.scheduled_date_start, at(2, 9))
        self.assertEqual(self._starts(), ["02 09:00", "02 11:00"])

    def test_an_order_that_took_more_time(self):
        booking = self._online()
        order = booking.work_order_id
        order.date_start = at(2, 8)
        order.scheduled_date_end = at(2, 10)
        self.assertEqual(booking.stop, at(2, 9))
        self.assertEqual(self._starts(), ["02 11:00"])
