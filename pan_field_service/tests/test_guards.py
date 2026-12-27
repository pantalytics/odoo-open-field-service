# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError
from odoo.tests import new_test_user

from .common import PNG, FieldServiceCase


class TestClosingStopsTheClock(FieldServiceCase):
    """An order closed any other way than Finish stops its running clock."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.timesheets = "project_id" in cls.env["account.analytic.line"]._fields
        if cls.timesheets:
            cls.employee = cls.env["hr.employee"].create(
                {"name": "Tess Technician", "user_id": cls.tech_user.id}
            )

    def started(self):
        order = self.as_tech(self.order(person=self.tech))
        with self.at("2026-12-10 08:00:00"):
            order.pan_action_start()
        self.assertTrue(order.pan_timer_running)
        return order.with_user(self.env.user)  # the office closes it

    def assert_stopped(self, order, hours):
        self.assertTrue(order.is_closed)
        self.assertFalse(order.pan_timer_running)
        self.assertFalse(order.pan_started_by_id)
        self.assertAlmostEqual(order.pan_duration, hours)
        self.assertNotIn(
            order,
            self.env["fsm.order"]
            .with_user(self.tech_user)
            .search(self.env["fsm.order"]._pan_my_work_today_domain()),
        )
        if self.timesheets:
            line = order.sudo().pan_timesheet_ids
            self.assertEqual(len(line), 1)
            self.assertAlmostEqual(line.unit_amount, hours)
            # Booked on the technician who started, not on the office.
            self.assertEqual(line.employee_id, self.employee)

    def test_oca_complete_stops_the_clock(self):
        order = self.started()
        with self.at("2026-12-10 09:30:00"):
            order.action_complete()
        self.assert_stopped(order, 1.5)

    def test_cancel_stops_the_clock(self):
        order = self.started()
        with self.at("2026-12-10 08:45:00"):
            order.action_cancel()
        self.assert_stopped(order, 0.75)

    def test_kanban_drag_to_a_closed_stage_stops_the_clock(self):
        order = self.started()
        with self.at("2026-12-10 10:00:00"):
            order.write(
                {"stage_id": self.env.ref("fieldservice.fsm_stage_cancelled").id}
            )
        self.assert_stopped(order, 2.0)


class TestTimeCannotBeForged(FieldServiceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if "project_id" in cls.env["account.analytic.line"]._fields:
            cls.env["hr.employee"].create({"name": "Tess", "user_id": cls.tech_user.id})

    def test_technician_cannot_write_the_time(self):
        order = self.as_tech(self.order(person=self.tech))
        for vals in (
            {"pan_duration": 40},
            {"pan_timer_running": True},
            {"pan_started_at": "2026-12-01 08:00:00"},
            {"date_start": "2026-12-01 08:00:00"},
            {"date_end": "2026-12-31 08:00:00"},
        ):
            with self.subTest(vals=vals), self.assertRaises(AccessError):
                order.write(vals)
        self.assertFalse(order.pan_duration)
        # Start and Stop still write it.
        with self.at("2026-12-10 08:00:00"):
            order.pan_action_start()
        with self.at("2026-12-10 08:30:00"):
            order.pan_action_stop()
        self.assertAlmostEqual(order.pan_duration, 0.5)

    def test_start_on_someone_elses_order_is_refused(self):
        order = self.order(person=self.other)
        with self.assertRaises(AccessError):
            self.as_tech(order).pan_action_start()

    def test_dispatcher_may_correct_the_time(self):
        dispatcher = new_test_user(
            self.env, login="disp", groups="fieldservice.group_fsm_dispatcher"
        )
        order = self.order(person=self.tech).with_user(dispatcher)
        order.write({"pan_duration": 2.0})
        self.assertEqual(order.pan_duration, 2.0)


class TestPhotosStayInTheirCompany(FieldServiceCase):
    def test_other_company_photos_are_out_of_reach(self):
        company_a = self.env.company
        company_b = self.env["res.company"].create({"name": "Company B"})
        user_a = new_test_user(
            self.env,
            login="fsm_a",
            groups="fieldservice.group_fsm_user_own",
            company_id=company_a.id,
            company_ids=[company_a.id],
        )
        location_b = (
            self.env["fsm.location"]
            .with_company(company_b)
            .create(
                {
                    "name": "B site",
                    "owner_id": self.customer.id,
                    "company_id": company_b.id,
                }
            )
        )
        order_b = (
            self.env["fsm.order"]
            .with_company(company_b)
            .create(
                {
                    "location_id": location_b.id,
                    "company_id": company_b.id,
                    "stage_id": self.env.ref("fieldservice.fsm_stage_new").id,
                    "team_id": self.env["fsm.team"]
                    .create({"name": "B team", "company_id": company_b.id})
                    .id,
                }
            )
        )
        photo_b = self.env["pan.fsm.photo"].create(
            {"order_id": order_b.id, "name": "B's meter", "image_1920": PNG}
        )
        order_a = self.order()
        photo_a = self.env["pan.fsm.photo"].create(
            {"order_id": order_a.id, "name": "A's meter", "image_1920": PNG}
        )
        Photo = self.env["pan.fsm.photo"].with_user(user_a)
        self.assertEqual(Photo.search([]), photo_a.with_user(user_a))
        with self.assertRaises(AccessError):
            photo_b.with_user(user_a).name = "Overwritten"
        with self.assertRaises(AccessError):
            photo_b.with_user(user_a).unlink()
        with self.assertRaises(AccessError):
            photo_b.with_user(user_a).read(["name"])


class TestTheOfficePlans(FieldServiceCase):
    """What a technician cannot do to an order over RPC, also not to their own."""

    def test_nothing_goes_to_an_order_of_somebody_else(self):
        mine = self.order(person=self.tech)
        other = self.order(person=self.other)
        pump = self.env["product.product"].create({"name": "Pump", "type": "consu"})
        lines = [
            self.env["pan.fsm.material"]
            .with_user(self.tech_user)
            .create({"order_id": mine.id, "product_id": pump.id}),
            self.env["pan.fsm.photo"]
            .with_user(self.tech_user)
            .create({"order_id": mine.id, "image_1920": PNG}),
        ]
        for line in lines:
            with self.assertRaises(AccessError), self.env.cr.savepoint():
                line.write({"order_id": other.id})
            self.assertEqual(line.order_id, mine)
        self.assertFalse(other.pan_material_ids or other.pan_photo_ids)

    def test_who_pays_when_and_who(self):
        order = self.as_tech(self.order(person=self.tech))
        for name, value in {
            "location_id": self.location.copy().id,
            "scheduled_date_start": "2026-12-20 08:00:00",
            "scheduled_date_end": "2026-12-20 09:00:00",
            "scheduled_duration": 5,
            "request_early": "2026-12-20 08:00:00",
            "person_id": self.other.id,
            "person_ids": [(4, self.other.id)],
            "team_id": order.team_id.id,
        }.items():
            with self.subTest(name), self.assertRaises(AccessError):
                order.write({name: value})
        planner = new_test_user(
            self.env, "planner", groups="fieldservice.group_fsm_dispatcher"
        )
        order.with_user(planner).scheduled_date_start = "2026-12-20 08:00:00"
