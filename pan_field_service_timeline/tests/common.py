# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_field_service.tests.common import FieldServiceCase
from odoo.tests import new_test_user

START, STOP = "scheduled_date_start", "scheduled_date_end"
FIELDS = [
    "display_name",
    "pan_is_cancelled",
    "pan_customer_id",
    "pan_title",
    "city",
    "stage_id",
    "pan_worker_ids",
    "pan_planned_hours",
    "pan_timeline_late",
    "pan_timeline_fixed",
    "pan_timeline_warning",
    "pan_timer_running",
    START,
    STOP,
]
# Monday 7 to Sunday 13 December 2026 in Amsterdam.
WEEK = {
    "start": "2026-12-06 23:00:00",
    "stop": "2026-12-13 23:00:00",
    "first_day": "2026-12-07",
    "last_day": "2026-12-13",
}


class TimelineCase(FieldServiceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.calendar = cls.env["resource.calendar"].create(
            {"name": "40 hours", "tz": "Europe/Amsterdam"}
        )
        cls.company = cls.env.company
        cls.company.resource_calendar_id = cls.calendar
        cls.company.fsm_order_allow_schedule_on_leave = False
        cls.planner = new_test_user(
            cls.env,
            login="tl_planner",
            name="Pia Planner",
            groups="fieldservice.group_fsm_dispatcher",
            tz="Europe/Amsterdam",
        )

    def plan(self, person=None, start="2026-12-10 08:00:00", hours=2, **values):
        """An order as the planner reads it."""
        order = self.order(person, start, scheduled_duration=hours, **values)
        return order.with_user(self.planner)

    def load(self, user=None, domain=(), group_by="pan_worker_ids", period=WEEK):
        Order = self.env["fsm.order"].with_user(user or self.planner)
        return Order.pan_gantt_load(
            list(domain), FIELDS, START, STOP, [group_by], period
        )

    def seen(self, order):
        """What the screen shows of an order, and sends along with a drag."""
        [raw] = order.read([START, STOP, "pan_worker_ids", "pan_customer_id"])
        return {
            START: raw[START] and str(raw[START]),
            STOP: raw[STOP] and str(raw[STOP]),
            "pan_worker_ids": raw["pan_worker_ids"],
            "pan_customer_id": raw["pan_customer_id"] and raw["pan_customer_id"][0],
        }

    def drag(self, order, **vals):
        order.pan_gantt_write(vals, self.seen(order))

    def day_off(self, name, day, **values):
        return self.env["resource.calendar.leaves"].create(
            {
                "name": name,
                "date_from": f"{day} 07:00:00",
                "date_to": f"{day} 16:00:00",
                "company_id": self.company.id,
                **values,
            }
        )
