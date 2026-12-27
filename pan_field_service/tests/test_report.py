# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging
from datetime import datetime, timedelta

from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from . import test_billed_once as billing
from .common import FieldServiceCase

_logger = logging.getLogger(__name__)
MANAGER = "fieldservice.group_fsm_manager"


class ReportCase(FieldServiceCase):
    def row(self, order):
        self.env.flush_all()
        self.env["pan.fsm.report"].invalidate_model()
        return self.env["pan.fsm.report"].browse(order.id)


@tagged("post_install", "-at_install")
class TestReport(ReportCase):
    """Work Orders Analysis."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager = new_test_user(cls.env, login="manager", groups=MANAGER)
        cls.start = datetime(2026, 12, 10, 8)

    def test_one_row_with_the_numbers(self):
        order = self.order(
            person=self.tech,
            start=self.start,
            scheduled_duration=2,
        )
        order.pan_duration = 3
        row = self.row(order).with_user(self.manager)
        self.assertEqual(row.order_id, order)
        self.assertEqual(row.person_id, self.tech)
        self.assertEqual(row.customer_id, self.customer)
        self.assertEqual((row.hours_planned, row.hours_worked), (2, 3))
        # Not over and not to invoice before it is Done.
        self.assertEqual((row.hours_over, row.hours_to_invoice), (0, 0))
        order.action_complete()
        row = self.row(order)
        self.assertEqual((row.hours_over, row.hours_to_invoice), (1, 3))
        self.assertEqual(
            row.with_user(self.manager).pan_action_open_order()["res_id"], order.id
        )
        total = (
            self.env["pan.fsm.report"]
            .with_user(self.manager)
            ._read_group(
                [("person_id", "=", self.tech.id)],
                ["person_id", "date:month"],
                ["__count", "hours_worked:sum", "material_to_invoice:sum_currency"],
            )
        )
        self.assertEqual(total[0][2:], (1, 3, 0))

    def test_on_time_or_late(self):
        def said(start, planned=self.start, **values):
            order = self.order(
                person=self.tech,
                start=planned,
                date_start=start,
                **values,
            )
            return self.row(order).punctuality

        self.assertEqual(said(self.start + timedelta(minutes=15)), "on_time")
        self.assertEqual(said(self.start + timedelta(minutes=16)), "late")
        unplanned = self.order(person=self.tech, date_start=self.start)
        unplanned.scheduled_date_start = False
        self.assertFalse(self.row(unplanned).punctuality)
        # Nobody started: late once its time has passed.
        self.assertEqual(said(False, planned=datetime(2020, 1, 1)), "late")
        self.assertFalse(said(False, planned=datetime(2090, 1, 1)))
        # Done without a clock: nobody knows. Cancelled: neither.
        done = self.order(person=self.tech, start=datetime(2020, 1, 1))
        done.pan_duration = 1
        done.action_complete()
        done.date_start = False
        self.assertFalse(self.row(done).punctuality)
        gone = self.order(person=self.tech, start=datetime(2020, 1, 1))
        gone.action_cancel()
        self.assertFalse(self.row(gone).punctuality)

    def test_who(self):
        order = self.order(person=self.tech)
        self.env.flush_all()
        menu = self.env.ref("pan_field_service.menu_pan_fsm_report")
        dispatcher = new_test_user(
            self.env, login="planner", groups="fieldservice.group_fsm_dispatcher"
        )
        for user in (self.tech_user, dispatcher):
            with self.subTest(user.login):
                report = self.env["pan.fsm.report"].with_user(user)
                with self.assertRaises(AccessError):
                    report.search([])
                with self.assertRaises(AccessError):
                    report.browse(order.id).read(["hours_worked"])
                self.assertNotIn(menu.id, menu.with_user(user)._visible_menu_ids())
        self.assertIn(menu.id, menu.with_user(self.manager)._visible_menu_ids())

    def test_another_company(self):
        order = self.order(person=self.tech)
        other = self.env["res.company"].create({"name": "Other"})
        self.manager.write({"company_ids": [(6, 0, other.ids)], "company_id": other.id})
        self.env.flush_all()
        report = self.env["pan.fsm.report"].with_user(self.manager)
        self.assertNotIn(order.id, report.search([]).ids)
        with self.assertRaises(AccessError):
            report.browse(order.id).read(["hours_worked"])

    def test_every_view_opens(self):
        self.order(person=self.tech)
        self.env.flush_all()
        report = self.env["pan.fsm.report"].with_user(self.manager)
        for kind in ("pivot", "graph", "list", "search"):
            self.assertTrue(report.get_view(view_type=kind)["arch"])
        for domain in (
            [("punctuality", "=", "late")],
            ["|", ("hours_to_invoice", ">", 0), ("material_to_invoice", ">", 0)],
        ):
            report.search_fetch(domain, list(report._fields), limit=5)


@tagged("post_install", "-at_install")
class TestReportMaterials(ReportCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.load_a_chart()
        cls.pump = cls.env["product.product"].create(
            {
                "name": "Pump",
                "type": "consu",
                "list_price": 100,
                "taxes_id": cls.env.company.account_sale_tax_id.ids,
            }
        )

    def same(self, order, invoiced, left):
        """The report, the numbers by hand and Create invoice agree."""
        row = self.row(order)
        self.assertAlmostEqual(row.material_invoiced, invoiced)
        self.assertAlmostEqual(row.material_to_invoice, left)
        rest = order._pan_materials_to_invoice() if order.is_closed else {}
        self.assertAlmostEqual(
            left,
            sum(n * m.price_unit * (1 - m.discount / 100) for m, n in rest.items()),
        )
        self.assertEqual(
            row.hours_to_invoice,
            order._pan_hours_to_invoice() if order.is_closed else 0,
        )

    def test_materials(self):
        order = self.order(person=self.tech)
        material = self.env["pan.fsm.material"].create(
            {"order_id": order.id, "product_id": self.pump.id, "quantity": 3}
        )
        material.write({"price_unit": 100, "discount": 10})
        self.same(order, 0, 0)
        order.action_complete()
        self.same(order, 0, 270)
        order.pan_action_create_invoice()
        invoice = order.invoice_ids
        self.same(order, 270, 0)
        invoice.invoice_line_ids.quantity = 2
        self.same(order, 180, 90)
        invoice.action_post()
        note = invoice._reverse_moves([{"invoice_date": invoice.invoice_date}])
        self.env.flush_all()
        self.same(order, 180, 90)  # a draft note gives nothing back
        note.action_post()
        self.same(order, 0, 270)

    def test_in_dozens(self):
        order = self.order(person=self.tech)
        self.env["pan.fsm.material"].create(
            {"order_id": order.id, "product_id": self.pump.id, "quantity": 24}
        )
        order.action_complete()
        order.pan_action_create_invoice()
        line = order.invoice_ids.invoice_line_ids
        line.product_uom_id = self.env.ref("uom.product_uom_dozen")
        line.write({"quantity": 1, "price_unit": 1200})
        self.same(order, 1200, 1200)

    def test_a_price_for_the_whole_work(self):
        order = self.order(person=self.tech)
        order.pan_duration = 4
        order.action_complete()
        self.same(order, 0, 0)
        self.assertEqual(self.row(order).hours_to_invoice, 4)
        whole = self.env["product.product"].create(
            {"name": "Repair", "type": "service"}
        )
        self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.customer.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": whole.id,
                            "product_uom_id": self.env.ref("uom.product_uom_unit").id,
                            "fsm_order_ids": [(6, 0, order.ids)],
                        },
                    )
                ],
            }
        )
        self.same(order, 0, 0)
        self.assertEqual(self.row(order).hours_to_invoice, 0)

    def test_sold_at_a_fixed_price(self):
        if "sale_line_id" not in self.env["fsm.order"]._fields:
            self.skipTest("fieldservice_sale is not installed")
        product = self.env["product.product"].create(
            {"name": "Visit", "type": "service"}
        )
        sale = self.env["sale.order"].create(
            {
                "partner_id": self.customer.id,
                "order_line": [(0, 0, {"product_id": product.id})],
            }
        )
        order = self.order(person=self.tech, sale_line_id=sale.order_line.id)
        order.pan_duration = 4
        order.action_complete()
        self.same(order, 0, 0)
        sale.action_cancel()
        self.assertEqual(order._pan_hours_to_invoice(), 4)
        self.same(order, 0, 0)


@tagged("post_install", "-at_install")
class TestReportAnyOrderOfEvents(billing.TestAnyOrderOfEvents):
    """The same random events: after each, the report has the hours that Create
    invoice has."""

    allow_inherited_tests_method = True
    ROUNDS = 5

    def setUp(self):
        super().setUp()
        _logger.info(
            "pan_field_service branch: report %s", "on" if self.sales else "off"
        )

    def check(self, order, seen):
        res = super().check(order, seen)
        self.env.flush_all()
        self.env["pan.fsm.report"].invalidate_model()
        row = self.env["pan.fsm.report"].browse(order.id)
        expected = order._pan_hours_to_invoice() if order.stage_id.is_invoiceable else 0
        self.assertAlmostEqual(row.hours_to_invoice, expected, 2, seen)
        self.assertAlmostEqual(row.hours_invoiced, order._pan_invoiced()[0], 2, seen)
        return res
