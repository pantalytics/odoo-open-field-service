# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.tests import Form, new_test_user

from .common import PNG, FieldServiceCase


class TestSecondCompany(FieldServiceCase):
    """People who are in the second company only."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_b = cls.env["res.company"].create({"name": "Company B"})
        only_b = {
            "company_id": cls.company_b.id,
            "company_ids": [(6, 0, cls.company_b.ids)],
        }
        cls.planner_b = new_test_user(
            cls.env, "plan_b", groups="fieldservice.group_fsm_dispatcher", **only_b
        )
        cls.tech_b = new_test_user(
            cls.env, "tech_b", groups="pan_field_service.group_technician", **only_b
        )
        cls.worker_b = cls.env["fsm.person"].create({"pan_user_id": cls.tech_b.id})
        if "project_id" in cls.env["account.analytic.line"]._fields:
            cls.env["hr.employee"].create(
                {
                    "name": "Bo",
                    "user_id": cls.tech_b.id,
                    "company_id": cls.company_b.id,
                }
            )
        cls.site_b = cls.env["res.partner"].create({"name": "Site B"})

    def test_plan_start_and_finish(self):
        action = self.site_b.with_user(self.planner_b).pan_action_new_work_order()
        Order = self.env["fsm.order"].with_user(self.planner_b)
        with Form(Order.with_context(**action["context"])) as form:
            form.pan_title = "Boiler"
            form.person_id = self.worker_b.with_user(self.planner_b)
            form.scheduled_date_start = "2026-12-10 08:00:00"
        order = form.record
        self.assertEqual(order.company_id, self.company_b)
        self.assertEqual(order.team_id.company_id, self.company_b)
        self.assertEqual(order.stage_id.name, "Scheduled")
        mine = order.with_user(self.tech_b)
        mine.pan_action_start()
        self.assertEqual(mine.stage_id.name, "In progress")
        mine.pan_action_stop()
        mine.write({"signature": PNG, "signed_by": "Ada Lovelace"})
        mine.pan_action_finish()
        self.assertTrue(mine.is_closed)
        # The next order uses the same team.
        second = Order.create({"location_id": order.location_id.id})
        self.assertEqual(second.team_id, order.team_id)


class TestStagesOfCompanies(FieldServiceCase):
    """Company B had order stages of its own before this module, C has none."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_b, cls.company_c = cls.env["res.company"].create(
            [{"name": "Company B"}, {"name": "Company C"}]
        )
        cls.ours = cls.env["fsm.stage"]
        for name in (
            "fieldservice.fsm_stage_new",
            "pan_field_service.fsm_stage_scheduled",
            "pan_field_service.fsm_stage_in_progress",
            "fieldservice.fsm_stage_completed",
            "fieldservice.fsm_stage_cancelled",
        ):
            cls.ours |= cls.env.ref(name)
        # As 1.4.0 left it: B has its own, so nobody else got the five.
        cls.ours.company_id = cls.env.company
        own = {"is_default": True, "company_id": cls.company_b.id}
        Stage = cls.env["fsm.stage"]  # OCA takes one at a time
        cls.intake = Stage.create({**own, "name": "Intake", "sequence": 12})
        Stage.create({**own, "name": "Ready", "sequence": 82, "is_closed": True})
        cls.env["fsm.stage"]._pan_share_stages()

    def planner(self, company):
        return new_test_user(
            self.env,
            f"plan_{company.id}",
            groups="fieldservice.group_fsm_dispatcher",
            company_id=company.id,
            company_ids=[(6, 0, company.ids)],
        )

    def new_order(self, company):
        planner = self.planner(company)
        site = self.env["res.partner"].create({"name": f"Site {company.name}"})
        location = self.env["fsm.location"].with_company(company)
        location = location._pan_for_partner(site)
        return (
            self.env["fsm.order"]
            .with_user(planner)
            .create(
                {
                    "location_id": location.id,
                    "person_id": self.tech.id,
                    "scheduled_date_start": "2026-12-10 08:00:00",
                }
            )
        )

    def columns(self, order):
        Stage = self.env["fsm.stage"].with_user(order.env.user)
        found = (
            self.env["fsm.order"]
            .with_user(order.env.user)
            ._read_group_stage_ids(Stage, [])
        )
        return found.mapped("name")

    def test_the_five_stages_are_for_every_company(self):
        self.assertFalse(self.ours.company_id)

    def test_a_company_with_its_own_stages(self):
        order = self.new_order(self.company_b)
        self.assertEqual(order.stage_id, self.intake)
        # Its board is what it was; a shared stage shows with an order in it.
        self.assertEqual(self.columns(order), ["Intake", "Ready"])
        order.action_complete()
        self.assertEqual(order.stage_id.name, "Done")

    def test_a_company_without_stages(self):
        order = self.new_order(self.company_c)
        self.assertEqual(order.stage_id.name, "Scheduled")
        self.assertEqual(
            self.columns(order),
            ["New", "Scheduled", "In progress", "Done", "Cancelled"],
        )

    def test_a_stage_added_later_changes_nothing(self):
        """The first company adds one of its own, marked as a default."""
        self.env["fsm.stage"].create(
            {"name": "Waiting for parts", "sequence": 60, "is_default": True}
        )
        self.assertEqual(self.order(person=self.tech).stage_id.name, "Scheduled")

    def test_a_stage_kept_to_one_company_again(self):
        self.env.ref(
            "pan_field_service.fsm_stage_scheduled"
        ).company_id = self.env.company
        order = self.new_order(self.company_c)
        self.assertEqual(order.stage_id.name, "New")

    def test_the_name_of_the_team_is_taken(self):
        self.env["fsm.team"].create(
            [
                {"name": "Field Service (Company C)", "active": False},
                {"name": "Field Service (Company C) 2"},
            ]
        )
        order = self.new_order(self.company_c)
        self.assertEqual(order.team_id.company_id, self.company_c)
        self.assertEqual(order.team_id.name, "Field Service (Company C) 3")
