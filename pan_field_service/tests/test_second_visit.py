# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime

from .common import FieldServiceCase


class TestSecondVisit(FieldServiceCase):
    def test_the_report_starts_at_the_first_visit(self):
        self.make_employees()
        order = self.order(person=self.tech)
        with self.at("2026-12-10 08:00:00"):
            self.as_tech(order).pan_action_start()
        with self.at("2026-12-10 10:00:00"):
            self.as_tech(order).pan_action_stop()
            self.as_tech(order)._pan_cant_do("A part is missing")
        order.write(
            {"person_id": self.other.id, "scheduled_date_start": "2026-12-14 08:00:00"}
        )
        with self.at("2026-12-14 08:30:00"):
            order.with_user(self.other_user).pan_action_start()
        with self.at("2026-12-14 09:30:00"):
            order.with_user(self.other_user).pan_action_stop()
        self.assertAlmostEqual(order.pan_duration, 3.0)
        self.assertEqual(order.date_start, datetime(2026, 12, 10, 8))
        self.assertEqual(order.date_end, datetime(2026, 12, 14, 9, 30))
