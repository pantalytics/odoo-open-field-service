# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from .common import FieldServiceCase
from .test_dutch import speak_dutch


@tagged("post_install", "-at_install")
class TestCustomerHears(FieldServiceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=False))
        cls.planner = new_test_user(
            cls.env,
            login="planner",
            name="Pia Planner",
            email="pia@example.com",
            groups="fieldservice.group_fsm_dispatcher",
            tz="Europe/Amsterdam",
        )
        cls.location.partner_id.tz = "Europe/Amsterdam"
        cls.texts = "sms.sms" in cls.env

    def sent(self, order, who=None):
        return order.message_ids.filtered(
            lambda m: (who or self.customer) in m.partner_ids
        ).sorted("id")

    def ics(self, message):
        return message.attachment_ids.raw.decode().replace("\r\n ", "")

    # On my way

    def on_my_way(self, order, minutes=30):
        mine = self.as_tech(order)
        action = mine.pan_action_on_my_way()
        wizard = mine.env["pan.fsm.finish"].browse(action["res_id"])
        wizard.minutes = minutes
        return wizard

    def test_on_my_way(self):
        order = self.order(person=self.tech)
        if self.texts:
            self.customer.phone = False  # a mail then
        with self.at("2026-12-10 08:02:00"):
            wizard = self.on_my_way(order)
            self.assertIn("ada@customer.example.com", wizard.send_to)
            wizard.action_confirm()
            wizard.action_confirm()  # pressed twice
        message = self.sent(order)
        self.assertEqual(len(message), 1)
        self.assertIn("Tess Technician is on the way", message.body)
        self.assertIn("9:35", message.body)
        self.assertEqual(message.author_id, self.tech_user.partner_id)
        mail = self.env["mail.mail"].search([("mail_message_id", "=", message.id)])
        self.assertEqual(mail.recipient_ids, self.customer)

    def test_on_my_way_in_a_text(self):
        """With Community's sms, and nothing leaves: it waits in the queue."""
        if not self.texts:
            self.skipTest("sms is not installed")
        order = self.order(person=self.tech)
        with self.at("2026-12-10 08:00:00"):
            wizard = self.on_my_way(order, minutes=10)
            self.assertIn("+31 20 123 4567", wizard.send_to)
            wizard.action_confirm()
        message = self.sent(order)
        text = self.env["sms.sms"].search([("mail_message_id", "=", message.id)])
        self.assertEqual(text.number, "+31201234567")
        self.assertEqual(text.state, "outgoing")
        self.assertIn("Tess Technician is on the way", text.body)
        self.assertIn("9:10", text.body)
        self.assertFalse(
            self.env["mail.mail"].search([("mail_message_id", "=", message.id)])
        )

    def test_not_on_my_way(self):
        order = self.order(person=self.tech)
        wizard = self.on_my_way(order)
        for minutes in (0, -5, 601):
            wizard.minutes = minutes
            with self.assertRaises(UserError):
                wizard.action_confirm()
        with self.assertRaises(AccessError):
            order.with_user(self.other_user).pan_action_on_my_way()
        with self.assertRaisesRegex(UserError, "not on"):
            order.with_user(self.planner).pan_action_on_my_way()
        order.action_cancel()
        with self.assertRaisesRegex(UserError, "already closed"):
            self.as_tech(order).pan_action_on_my_way()
        wizard.minutes = 5
        with self.assertRaisesRegex(UserError, "already closed"):
            wizard.action_confirm()
        self.assertFalse(self.sent(order).filtered(lambda m: "way" in m.body))

    def test_nobody_to_tell(self):
        self.customer.write({"email": False, "phone": False})
        order = self.order(person=self.tech)
        said = self.as_tech(order).pan_action_on_my_way()
        self.assertIn("The customer has no", said["params"]["message"])

    def test_the_contact_in_their_language(self):
        speak_dutch(self.env)
        contact = self.env["res.partner"].create(
            {"name": "Jan", "email": "jan@example.com", "lang": "nl_NL"}
        )
        self.location.contact_id = contact
        order = self.order(person=self.tech)
        with self.at("2026-12-10 07:30:00"):
            self.on_my_way(order).action_confirm()
            order.with_user(self.planner).pan_action_send_appointment()
            messages = self.sent(order, contact)
        self.assertIn("is onderweg", messages[0].body)
        self.assertIn("Je afspraak is op", messages[1].body)
        self.assertFalse(self.sent(order))

    # The appointment

    def test_the_office_sends_the_appointment(self):
        order = self.order(person=self.tech, pan_title="Boiler, cellar; left")
        office = order.with_user(self.planner)
        with self.at("2026-12-01 08:00:00"):
            self.assertEqual(office.pan_appointment_news, "confirmed")
            office.pan_action_send_appointment()
            office.pan_action_send_appointment()  # pressed twice
        message = self.sent(order)
        self.assertEqual(len(message), 1)
        self.assertIn("Thursday, December 10, 2026, 09:00 AM", message.body)
        self.assertIn("Tess Technician", message.body)
        first = self.ics(message)
        self.assertIn("DTSTART:20261210T080000Z", first)
        self.assertIn("Boiler\\, cellar\\; left", first)
        with self.at("2026-12-02 08:00:00"):
            office.scheduled_date_start = "2026-12-11 12:00:00"
            self.assertEqual(len(self.sent(order)), 1, "not by itself")
            self.assertEqual(office.pan_appointment_news, "changed")
            office.pan_action_send_appointment()
        moved = self.sent(order)[-1]
        self.assertIn("was moved", moved.body)
        with self.at("2026-12-03 08:00:00"):
            office.action_cancel()
            self.assertEqual(office.pan_appointment_news, "cancelled")
            office.pan_action_send_appointment()
            self.assertFalse(office.pan_appointment_news)
            with self.assertRaisesRegex(UserError, "no appointment"):
                order.sudo().pan_told_on = False
                office.pan_action_send_appointment()
        gone = self.sent(order)[-1]
        self.assertIn("is cancelled", gone.body)
        self.assertIn("December 11", gone.body)
        uids = set()
        for number, sent in enumerate((message, moved, gone)):
            text = self.ics(sent)
            lines = dict(line.split(":", 1) for line in text.split("\r\n") if line)
            uids.add(lines["UID"])
            self.assertEqual(lines["STATUS"] == "CANCELLED", number == 2)
        self.assertEqual(len(uids), 1)

    def test_cancelled_a_moment_after_it_was_sent(self):
        order = self.order(person=self.tech)
        office = order.with_user(self.planner)
        with self.at("2026-12-01 08:00:00"):
            office.pan_action_send_appointment()
            office.action_cancel()
            office.pan_action_send_appointment()
            office.pan_action_send_appointment()  # pressed twice
        self.assertEqual(len(self.sent(order)), 2)
        self.assertIn("is cancelled", self.sent(order)[-1].body)

    def test_a_technician_sends_no_appointment(self):
        order = self.order(person=self.tech)
        with self.at("2026-12-01 08:00:00"), self.assertRaises(AccessError):
            self.as_tech(order).pan_action_send_appointment()

    def test_by_itself(self):
        self.env.company.pan_mail_appointment = True
        office = self.env["fsm.order"].with_user(self.planner)
        with self.at("2026-12-01 08:00:00"):
            order = office.create({"location_id": self.location.id})
            order.scheduled_date_start = "2026-12-10 08:00:00"
            self.assertFalse(self.sent(order), "nobody comes yet")
            order.person_id = self.tech
            self.assertEqual(len(self.sent(order)), 1)
            order.write({"pan_title": "Other", "scheduled_duration": 3})
            order.person_id = self.other
            self.assertEqual(len(self.sent(order)), 1, "the same time")
            order.scheduled_date_start = "2026-12-12 08:00:00"
            self.assertIn("was moved", self.sent(order)[-1].body)
            order.scheduled_date_start = False
            self.assertEqual(len(self.sent(order)), 2, "another time follows")
            order.scheduled_date_start = "2026-12-14 08:00:00"
            order.action_cancel()
            self.assertIn("is cancelled", self.sent(order)[-1].body)
            self.assertEqual(len(self.sent(order)), 4)

    def test_several_at_once(self):
        self.env.company.pan_mail_appointment = True
        with self.at("2026-12-01 08:00:00"):
            orders = self.order(person=self.tech) | self.order(person=self.tech)
            orders.with_user(self.planner).write(
                {"scheduled_date_start": "2026-12-15 08:00:00"}
            )
        for order in orders:
            self.assertEqual(len(self.sent(order)), 1)

    def test_not_from_the_system_and_not_for_the_past(self):
        self.env.company.pan_mail_appointment = True
        Order = self.env["fsm.order"]
        values = {
            "location_id": self.location.id,
            "person_id": self.tech.id,
            "scheduled_date_start": "2026-12-10 08:00:00",
        }
        with self.at("2026-12-01 08:00:00"):
            imported = Order.sudo().create(values)
            imported |= (
                Order.with_user(self.planner)
                .with_context(import_file=True)
                .create(values)
            )
        with self.at("2026-12-20 08:00:00"):
            past = Order.with_user(self.planner).create(values)
            with self.assertRaisesRegex(UserError, "no appointment"):
                past.pan_action_send_appointment()
        for order in imported | past:
            self.assertFalse(self.sent(order))

    def test_the_plan_stands_without_a_mail(self):
        self.env.company.pan_mail_appointment = True
        with self.at("2026-12-01 08:00:00"):
            self.customer.email = False
            order = self.order(person=self.tech).with_user(self.planner)
            order.scheduled_date_start = "2026-12-12 08:00:00"
            self.assertIn("no email address", order.message_ids[0].body)
            self.assertFalse(order.pan_told_start)
            self.customer.email = "ada@customer.example.com"
            self.env.ref(
                "pan_field_service.mail_template_appointment_confirmed"
            ).unlink()
            order.scheduled_date_start = "2026-12-13 08:00:00"
            self.assertIn("was deleted", order.message_ids[0].body)
            self.assertFalse(order.pan_told_start)

    def test_summer_time(self):
        order = self.order(person=self.tech, start="2027-03-28 07:00:00")
        text = order._pan_when(order.scheduled_date_start)
        self.assertIn("9:00", text)
        self.assertIn(
            "8:00", order._pan_when(order.scheduled_date_start.replace(day=27))
        )

    def test_a_series_is_no_pile_of_mail(self):
        """The customer hears of the visit that was planned, and of a later one only
        when that one was told to them."""
        self.env.company.pan_mail_appointment = True
        with self.at("2026-12-01 08:00:00"):
            order = self.order().with_user(self.planner)
            order.write(
                {
                    "person_id": self.tech.id,
                    "scheduled_date_start": "2026-12-03 09:00:00",
                    "pan_recurring": True,
                    "pan_repeat_unit": "week",
                    "pan_repeat_type": "after",
                    "pan_repeat_number": 4,
                }
            )
            visits = (order.pan_repeat_id.order_ids - order).sorted("pan_repeat_date")
            self.assertEqual(len(visits), 3)
            self.assertEqual(len(self.sent(order)), 1)
            self.assertFalse(self.sent(visits))
            visits[0].with_user(self.planner).pan_action_send_appointment()
            order.write(
                {
                    "scheduled_date_start": "2026-12-03 13:00:00",
                    "pan_repeat_update": "later",
                }
            )
        self.assertEqual(visits[1].scheduled_date_start.hour, 13)
        self.assertEqual(len(self.sent(order)), 2)
        self.assertEqual(len(self.sent(visits[0])), 2)
        self.assertFalse(self.sent(visits[1:]))
