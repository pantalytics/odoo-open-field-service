# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime, timedelta, timezone

from odoo import fields
from odoo.addons.pan_field_service.tests.common import PNG as _PNG
from odoo.addons.pan_field_service.tests.test_two_people import ClockCase

PNG = _PNG.decode()


def ms(moment):
    return int(moment.replace(tzinfo=timezone.utc).timestamp() * 1000)


class Phone:
    """A phone of somebody: it read an order, and does things to it later."""

    count = 0

    def __init__(self, case, order, user=None):
        Phone.count += 1
        self.case = case
        self.device = f"device-{Phone.count:04d}"
        self.user = user or case.tech_user
        self.order = order.with_user(self.user)
        self.read()

    def read(self):
        self.shown = self.order._pan_offline_order()
        self.base = self.shown["base"]

    def action(self, kind, at=None, sent=None, order=None, key=None, base=None, **data):
        Phone.count += 1
        now = fields.Datetime.now()
        return {
            "key": key or f"action-{Phone.count:06d}",
            "device": self.device,
            "order": order or self.order.id,
            "kind": kind,
            "at": ms(at or now),
            "sent": ms(sent or now),
            "base": self.base if base is None else base,
            "data": data,
        }

    def send(self, kind, **options):
        return self.take(self.action(kind, **options))

    def take(self, action):
        orders = self.case.env["fsm.order"].with_user(self.user)
        answer = orders._pan_offline_take(action)
        self.case.env.invalidate_all()
        return answer

    def does(self, kind, **options):
        self.case.assertEqual(self.send(kind, **options), {"done": True}, kind)


class OfflineCase(ClockCase):
    def refused(self, answer, words):
        self.assertRegex(answer.get("refused") or "nothing was refused", words)
        self.assertNotIn("done", answer)

    def clock(self, hour, minute=0, day=10, second=0):
        return datetime(2026, 12, day, hour, minute, second)

    def later(self, moment, **delta):
        return moment + timedelta(**delta)
