# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_field_service import uninstall_hook
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, new_test_user

from .common import FieldServiceCase


class TestSetup(FieldServiceCase):
    def test_stages_in_order(self):
        stages = self.env["fsm.stage"].search(
            [("stage_type", "=", "order")], order="sequence"
        )
        self.assertEqual(
            stages.mapped("name"),
            ["New", "Scheduled", "In progress", "Done", "Cancelled"],
        )
        done = self.env.ref("fieldservice.fsm_stage_completed")
        self.assertTrue(done.is_closed)
        self.assertTrue(done.is_invoiceable)
        self.assertTrue(self.env.ref("fieldservice.fsm_stage_cancelled").is_closed)

    def test_default_team(self):
        team = self.env.ref("fieldservice.fsm_team_default")
        self.assertEqual(team.name, "Field Service")
        self.assertEqual(self.order().team_id, team)

    def test_order_with_a_person_and_a_time_is_scheduled(self):
        new = self.env.ref("fieldservice.fsm_stage_new")
        scheduled = self.env.ref("pan_field_service.fsm_stage_scheduled")
        self.assertEqual(self.order(start=False).stage_id, new)
        self.assertEqual(self.order(person=self.tech, start=False).stage_id, new)
        self.assertEqual(self.order(person=self.tech).stage_id, scheduled)
        later = self.order(start=False)
        later.write(
            {"person_id": self.tech.id, "scheduled_date_start": "2026-12-11 09:00:00"}
        )
        self.assertEqual(later.stage_id, scheduled)

    def test_technician_group_sees_own_orders_only(self):
        group = self.env.ref("pan_field_service.group_technician")
        self.assertIn(group, self.tech_user.group_ids)
        mine = self.order(person=self.tech)
        theirs = self.order(person=self.other)
        unassigned = self.order()
        visible = (
            self.env["fsm.order"]
            .with_user(self.tech_user)
            .search([("id", "in", (mine | theirs | unassigned).ids)])
        )
        self.assertEqual(visible, mine)
        with self.assertRaises(AccessError):
            theirs.with_user(self.tech_user).read(["name"])
        # A second worker on the order is let in too.
        theirs.person_ids = self.tech
        self.assertTrue(theirs.with_user(self.tech_user).read(["name"]))

    def test_technician_cannot_create_orders(self):
        with self.assertRaises(AccessError):
            self.env["fsm.order"].with_user(self.tech_user).create(
                {"location_id": self.location.id}
            )

    def test_customer_phone_and_route(self):
        order = self.order(person=self.tech)
        self.assertEqual(order.pan_customer_id, self.customer)
        self.assertEqual(order.pan_customer_phone, "+31 20 123 4567")
        self.assertEqual(
            order.pan_address, "Keizersgracht 1, 1015 CJ Amsterdam, Netherlands"
        )
        self.assertEqual(
            order.pan_maps_url,
            "https://www.google.com/maps/search/?api=1&query="
            "Keizersgracht+1%2C+1015+CJ+Amsterdam%2C+Netherlands",
        )
        contact = self.env["res.partner"].create(
            {"name": "Bob Onsite", "phone": "+31 6 1111 2222"}
        )
        self.location.contact_id = contact
        self.assertEqual(order.pan_customer_phone, "+31 6 1111 2222")

    def test_subject_is_in_the_order_name(self):
        order = self.order(pan_title="Boiler makes noise")
        self.assertEqual(order.display_name, f"{order.name} Boiler makes noise")
        found = self.env["fsm.order"].name_search("makes noise")
        self.assertEqual([i for i, _name in found], order.ids)

    def test_uninstall_leaves_no_order_without_a_stage(self):
        order = self.order(person=self.tech)
        self.assertEqual(
            order.stage_id, self.env.ref("pan_field_service.fsm_stage_scheduled")
        )
        uninstall_hook(self.env)
        self.assertEqual(order.stage_id, self.env.ref("fieldservice.fsm_stage_new"))

    def test_setup_over_stages_and_teams_in_use(self):
        """Field Service was there first, with its own stages and team."""
        Stage = self.env["fsm.stage"]
        for name in ("fsm_stage_scheduled", "fsm_stage_in_progress"):
            self.env.ref(f"pan_field_service.{name}").unlink()
        self.env["ir.model.data"].search(
            [("module", "=", "fieldservice"), ("name", "=", "fsm_team_default")]
        ).unlink()
        for n in (*range(20, 40), 50, 60):
            Stage.create({"name": f"Own {n}", "sequence": n})
        Stage._pan_setup()
        stages = Stage.search([("stage_type", "=", "order")], order="sequence")
        numbers = stages.mapped("sequence")
        self.assertEqual(len(numbers), len(set(numbers)))
        names = stages.mapped("name")
        self.assertLess(names.index("New"), names.index("Scheduled"))
        self.assertLess(names.index("Scheduled"), names.index("In progress"))
        self.assertLess(names.index("In progress"), names.index("Done"))
        self.assertEqual(self.order(person=self.tech).stage_id.name, "Scheduled")

    def test_an_order_never_starts_closed(self):
        self.env.ref("fieldservice.fsm_stage_new").active = False
        order = self.order(start=False)
        self.assertEqual(order.stage_id.name, "Scheduled")
        self.assertFalse(order.is_closed)
        self.env["fsm.stage"].search([("is_closed", "=", False)]).active = False
        with self.assertRaisesRegex(ValidationError, "needs an open stage"):
            self.order()

    def test_the_crons_of_our_own(self):
        """One makes the recurring visits, one looks up addresses, and neither mails
        anybody about old orders."""
        jobs = self.env["ir.model.data"].search(
            [("module", "=", "pan_field_service"), ("model", "=", "ir.cron")]
        )
        self.assertEqual(
            set(jobs.mapped("name")), {"cron_make_visits", "cron_geo_look_up"}
        )
        self.order(person=self.tech, start="2020-01-01 08:00:00")
        mails = self.env["mail.mail"].search_count([])
        messages = self.env["mail.message"].search_count([])
        orders = self.env["fsm.order"].search_count([])
        with self.enter_registry_test_mode():
            for job in jobs:
                self.env.ref(job.complete_name).method_direct_trigger()
        self.assertEqual(self.env["mail.mail"].search_count([]), mails)
        self.assertEqual(self.env["mail.message"].search_count([]), messages)
        self.assertEqual(self.env["fsm.order"].search_count([]), orders)

    def employee_for_tech(self):
        if "project_id" in self.env["account.analytic.line"]._fields:
            self.env["hr.employee"].create(
                {"name": "Tess", "user_id": self.tech_user.id}
            )

    def test_the_stage_scheduled_can_be_deleted(self):
        self.employee_for_tech()
        self.env.ref("pan_field_service.fsm_stage_scheduled").unlink()
        new = self.env.ref("fieldservice.fsm_stage_new")
        order = self.order(person=self.tech)
        self.assertEqual(order.stage_id, new)
        self.as_tech(order).pan_action_start()
        self.assertEqual(order.stage_id.name, "In progress")
        uninstall_hook(self.env)
        self.assertEqual(order.stage_id, new)

    def test_the_stages_in_progress_and_new_can_be_deleted(self):
        self.employee_for_tech()
        order = self.order(person=self.tech)
        scheduled = order.stage_id
        self.env.ref("pan_field_service.fsm_stage_in_progress").unlink()
        self.as_tech(order).pan_action_start()
        self.assertEqual(order.stage_id, scheduled)
        new = self.env.ref("fieldservice.fsm_stage_new")
        with self.assertRaisesRegex(UserError, "Archive it instead"):
            new.unlink()
        # Before this module it could be: a database without it exists.
        new.with_context(_force_unlink=True).unlink()
        waiting = self.env["fsm.stage"].create(
            {"name": "Waiting", "sequence": 40, "is_default": True}
        )
        self.assertEqual(self.order(person=self.tech).stage_id, waiting)
        uninstall_hook(self.env)
        self.assertEqual(order.stage_id, waiting)


class TestWorkers(FieldServiceCase):
    """The worker form links to the login, or a technician sees no orders."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager = new_test_user(
            cls.env,
            login="boss",
            groups="fieldservice.group_fsm_manager,base.group_partner_manager",
        )
        cls.newcomer = new_test_user(cls.env, login="nina", groups="base.group_user")

    def test_a_worker_with_a_user_sees_their_orders(self):
        with Form(self.env["fsm.person"].with_user(self.manager)) as form:
            form.pan_user_id = self.newcomer
            self.assertEqual(form.name, self.newcomer.name)
        worker = form.record
        self.assertEqual(worker.partner_id, self.newcomer.partner_id)
        self.assertEqual(worker.pan_user_id, self.newcomer)
        self.assertEqual(
            self.newcomer.action_id.id,
            self.env.ref("pan_field_service.action_my_work_today_window").id,
        )
        order = self.order(person=worker)
        self.assertTrue(order.with_user(self.newcomer).read(["name"]))

    def test_a_worker_without_a_user(self):
        with Form(self.env["fsm.person"].with_user(self.manager)) as form:
            form.name = "Sub Contractor"
        worker = form.record
        self.assertFalse(worker.pan_user_id)
        worker.with_user(self.manager).write({"pan_user_id": False, "phone": "1"})

    def test_a_worker_keeps_their_user(self):
        worker = self.env["fsm.person"].create({"pan_user_id": self.newcomer.id})
        with self.assertRaisesRegex(UserError, "keeps their user"):
            worker.with_user(self.manager).pan_user_id = False

    def test_another_user_for_a_worker_whose_clock_runs(self):
        """The first user cannot open the order any more to press Stop."""
        if "project_id" in self.env["account.analytic.line"]._fields:
            self.env["hr.employee"].create(
                {"name": "Tess", "user_id": self.tech_user.id}
            )
        order = self.order(person=self.tech)
        with self.at("2026-12-10 08:00:00"):
            self.as_tech(order).pan_action_start()
        with self.at("2026-12-10 09:30:00"):
            self.tech.with_user(self.manager).pan_user_id = self.newcomer
        self.assertFalse(order.pan_timer_running)
        self.assertAlmostEqual(order.pan_duration, 1.5)
        if "project_id" in self.env["account.analytic.line"]._fields:
            self.assertEqual(order.pan_timesheet_ids.employee_id.name, "Tess")
        # Another worker for the first user, who goes on.
        again = self.env["fsm.person"].create({"pan_user_id": self.tech_user.id})
        self.as_tech(self.order(person=again)).pan_action_start()

    def test_link_a_worker_who_is_there_already(self):
        worker = self.env["fsm.person"].create({"name": "Nina"})
        self.assertFalse(worker.pan_user_id)
        worker.with_user(self.manager).pan_user_id = self.newcomer
        self.assertEqual(worker.partner_id, self.newcomer.partner_id)
        with self.assertRaisesRegex(UserError, "already a worker"):
            self.env["fsm.person"].create({"pan_user_id": self.newcomer.id})

    def test_rights_the_user_has_are_kept(self):
        self.env["fsm.person"].create({"pan_user_id": self.manager.id})
        technician = self.env.ref("pan_field_service.group_technician")
        self.assertNotIn(technician, self.manager.group_ids)

    def test_a_manager_cannot_change_the_users_address(self):
        """Its password reset would go there."""
        mail = self.newcomer.email
        self.env["fsm.person"].with_user(self.manager).create(
            {"pan_user_id": self.newcomer.id, "email": "else@example.com"}
        )
        self.assertEqual(self.newcomer.email, mail)

    def test_only_a_manager_gives_the_right(self):
        dispatcher = new_test_user(
            self.env,
            login="disp2",
            groups="fieldservice.group_fsm_dispatcher,base.group_partner_manager",
        )
        worker = self.env["fsm.person"].create({"name": "Nina"})
        with self.assertRaises(AccessError):
            worker.with_user(dispatcher).pan_user_id = self.newcomer
