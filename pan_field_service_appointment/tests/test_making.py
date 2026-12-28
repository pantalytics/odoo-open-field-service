# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import tagged

from .common import WorkOrderCase, at


@tagged("post_install", "-at_install")
class TestMaking(WorkOrderCase):
    def test_a_booking_makes_one_order(self):
        self.customer.write({"street": "Main 1", "city": "Ghent"})
        booking = self._online(who=self.ann)
        order = booking.work_order_id
        self.assertEqual(len(order), 1)
        self.assertEqual(order.pan_title, "Advice")
        self.assertEqual(order.scheduled_date_start, booking.start)
        self.assertEqual(order.scheduled_date_end, booking.stop)
        self.assertEqual(order.person_id, self.ann_worker)
        self.assertEqual(order.location_id.partner_id, self.customer)
        self.assertEqual(order.location_id.street, "Main 1")
        self.assertEqual(order.pan_booking_ids, booking)
        self.assertEqual(
            order.stage_id, self.env.ref("pan_field_service.fsm_stage_scheduled")
        )
        booking.write({"note": "x"})
        booking.with_user(self.pia).action_create_work_order()
        self.assertEqual(self.env["fsm.order"].search([("id", ">=", order.id)]), order)

    def test_a_customer_without_an_address(self):
        booking = self._online(who=self.ann)
        location = booking.work_order_id.location_id
        self.assertEqual(location.partner_id, self.customer)
        self.assertFalse(location.street)

    def test_only_with_the_switch(self):
        self.kind.create_work_order = False
        booking = self._online(who=self.ann)
        self.assertFalse(booking.work_order_id)
        self.assertFalse(self._activities(booking))

    def test_a_colleague_who_is_no_worker(self):
        self.ann_worker.active = False
        booking = self._online(who=self.ann)
        self.assertTrue(booking.work_order_id)
        self.assertFalse(booking.work_order_id.person_id)

    def test_a_request_waits(self):
        self.kind.auto_confirm = False
        booking = self._online(who=self.ann)
        self.assertEqual(booking.state, "request")
        self.assertFalse(booking.work_order_id)
        with self.assertRaises(UserError):
            booking.with_user(self.pia).action_create_work_order()
        booking.with_user(self.pia).action_confirm()
        order = booking.work_order_id
        self.assertTrue(order)
        booking.with_user(self.pia).action_confirm()
        self.assertEqual(booking.work_order_id, order)

    def test_type_team_and_template(self):
        order_type = self.env["fsm.order.type"].create({"name": "Install"})
        other_type = self.env["fsm.order.type"].create({"name": "Repair"})
        teams = self.env["fsm.team"].create([{"name": "North"}, {"name": "South"}])
        category = self.env["fsm.category"].create({"name": "Electric"})
        template = self.env["fsm.template"].create(
            {
                "name": "Boiler",
                "type_id": other_type.id,
                "team_id": teams[1].id,
                "category_ids": [Command.set(category.ids)],
                "instructions": "Close the gas first",
            }
        )
        self.kind.work_order_template_id = template
        order = self._online(who=self.ann).work_order_id
        self.assertEqual(order.template_id, template)
        self.assertEqual(order.type, other_type)
        self.assertEqual(order.team_id, teams[1])
        self.assertEqual(order.category_ids, category)
        self.assertIn("Close the gas first", str(order.todo))
        self.kind.write(
            {"work_order_type_id": order_type.id, "work_order_team_id": teams[0].id}
        )
        order = self._online(start=at(2, 9), who=self.ann).work_order_id
        self.assertEqual(order.type, order_type)
        self.assertEqual(order.team_id, teams[0])

    def test_answers_in_the_description(self):
        question = self.env["pan.appointment.question"].create(
            {
                "name": "Which boiler?",
                "type_ids": [Command.set(self.kind.ids)],
                "question_type": "char",
            }
        )
        booking = self._online(
            who=self.ann,
            contact_name="Carla's neighbour",
            phone="012 34",
            answer_ids=[
                Command.create(
                    {"question_id": question.id, "value_text": "<b>Old</b>\nand red"}
                )
            ],
        )
        text = str(booking.work_order_id.description)
        self.assertIn("Which boiler?", text)
        self.assertIn("&lt;b&gt;Old&lt;/b&gt;", text)
        self.assertIn("neighbour", text)
        self.assertIn("012 34", text)
        self.assertNotIn("carla@example.com", text)

    def test_the_customer_hears_it_once(self):
        self.env.company.pan_mail_appointment = True
        booking = self._online(who=self.ann)
        self.assertEqual(len(self._mails(self.customer)), 1)
        self.assertEqual(len(self._mails(self.ann.partner_id)), 1)
        order = booking.work_order_id.with_user(self.pia)
        self.assertFalse(order.pan_appointment_news)

    def test_an_import_makes_nothing(self):
        booking = (
            self.env["pan.appointment.booking"]
            .with_context(pan_appointment_import=True)
            .create(
                {
                    "type_id": self.kind.id,
                    "start": at(2, 8),
                    "stop": at(2, 9),
                    "partner_id": self.customer.id,
                    "user_id": self.ann.id,
                    "state": "booked",
                }
            )
        )
        self.assertFalse(booking.work_order_id)
        booking.with_context(pan_appointment_import=True).write({"start": at(2, 7)})
        self.assertFalse(booking.work_order_id)
        # What was booked before the switch gets one by hand.
        booking.with_user(self.pia).action_create_work_order()
        self.assertEqual(booking.work_order_id.scheduled_date_start, at(2, 7))

    def test_booked_again_after_the_order_was_deleted(self):
        booking = self._online(who=self.ann)
        booking._cancel()
        # Only a New one can be deleted, as in OCA's module.
        booking.work_order_id.stage_id = self.env.ref("fieldservice.fsm_stage_new")
        booking.work_order_id.unlink()
        self.assertFalse(booking.work_order_id)
        booking.with_user(self.pia).write({"state": "booked"})
        self.assertEqual(booking.work_order_id.scheduled_date_start, at(2, 8))

    def test_a_booking_goes_on_when_the_order_cannot_be_made(self):
        """The customer is not to blame that the office cannot make it."""
        self.patch(
            type(self.env["pan.appointment.booking"]),
            "_get_work_order_location",
            lambda self: (_ for _ in ()).throw(UserError("No place for it")),
        )
        booking = self._online(who=self.ann)
        self.assertEqual(booking.state, "booked")
        self.assertFalse(booking.work_order_id)
        activity = self._activities(booking)
        self.assertEqual(activity.user_id, self.pia)
        self.assertIn("No place for it", activity.note)

    def test_who_may_what(self):
        booking = self._online(who=self.ann)
        order = booking.work_order_id
        other = self._online(start=at(2, 9), who=self.bob)
        for vals in ({"work_order_id": other.work_order_id.id}, {"work_order_id": 0}):
            with self.assertRaises(AccessError):
                booking.with_user(self.pia).write(vals)
        with self.assertRaises(AccessError):
            booking.with_user(self.ann).action_create_work_order()
        # Each technician sees their own, from both sides.
        mine = booking.with_user(self.ann)
        self.assertEqual(mine.action_work_order()["res_id"], order.id)
        self.assertEqual(order.with_user(self.ann).pan_booking_count, 1)
        with self.assertRaises(AccessError):
            other.work_order_id.with_user(self.ann).read(["name"])

    def test_a_default_does_not_come_in(self):
        other = self._online(start=at(2, 9), who=self.bob).work_order_id
        Booking = self.env["pan.appointment.booking"].with_user(self.pia)
        booking = Booking.with_context(
            default_work_order_id=other.id,
            default_stage_id=self.env.ref("fieldservice.fsm_stage_completed").id,
            default_person_id=self.bob_worker.id,
        ).create(
            {
                "type_id": self.kind.id,
                "start": at(2, 8),
                "user_id": self.ann.id,
                "partner_id": self.customer.id,
            }
        )
        order = booking.sudo().work_order_id
        self.assertTrue(order)
        self.assertNotEqual(order, other)
        self.assertEqual(order.person_id, self.ann_worker)
        self.assertFalse(order.is_closed)

    def test_the_company_of_the_type(self):
        company = self.env["res.company"].create({"name": "Second"})
        self.env.user.company_ids |= company
        (self.ann | self.pia).company_ids |= company
        foreign = self.env["fsm.location"].create(
            {
                "name": "Of the first",
                "owner_id": self.customer.id,
                "company_id": self.env.company.id,
            }
        )
        kind = self._type(company_id=company.id, create_work_order=True)
        order = self._online(kind, who=self.ann).work_order_id
        self.assertEqual(order.company_id, company)
        self.assertNotEqual(order.location_id, foreign)
        self.assertEqual(order.location_id.partner_id, self.customer)
        self.assertEqual(order.stage_id.company_id | company, company)

    def test_a_copy_of_a_type_and_a_booking(self):
        order_type = self.env["fsm.order.type"].create({"name": "Install"})
        self.kind.work_order_type_id = order_type
        copy = self.kind.copy()
        self.assertTrue(copy.create_work_order)
        self.assertEqual(copy.work_order_type_id, order_type)
        order_type.unlink()
        self.assertTrue(self._online(who=self.ann).work_order_id)
