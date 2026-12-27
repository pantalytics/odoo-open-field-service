# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_appointments.tests.common import MailCase, at
from odoo.fields import Command


class WorkOrderCase(MailCase):
    """The colleagues of the appointments are workers too, and Pia plans."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        groups = "base.group_user,pan_field_service.group_technician"
        for user in cls.ann | cls.bob:
            user.group_ids = [
                Command.set([cls.env.ref(g).id for g in groups.split(",")])
            ]
        Person = cls.env["fsm.person"]
        cls.ann_worker = Person.create({"partner_id": cls.ann.partner_id.id})
        cls.bob_worker = Person.create({"partner_id": cls.bob.partner_id.id})
        cls.pia = cls._user(
            "pia",
            "base.group_user,fieldservice.group_fsm_dispatcher,"
            "pan_appointments.group_user",
        )
        cls.kind.write(
            {
                "create_work_order": True,
                "user_id": cls.pia.id,
                "user_ids": [Command.set((cls.ann | cls.bob).ids)],
            }
        )

    def _activities(self, record):
        return record.sudo().activity_ids

    def _move(self, booking, start, **vals):
        """In the office, on the booking."""
        booking = booking.with_user(self.pia)
        booking.write({"start": start, "stop": start.replace(hour=start.hour + 1)})
        return booking


__all__ = ["WorkOrderCase", "at"]
