# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging

from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import FieldServiceCase

_logger = logging.getLogger(__name__)


# After every module: Sales Timesheets loads after this one.
@tagged("post_install", "-at_install")
class TestHoursOnASalesOrder(FieldServiceCase):
    """With sale_timesheet a project can bill its hours on a sales order:
    Create invoice leaves those out. CI runs with and without it."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        lines = cls.env["account.analytic.line"]
        cls.sales = {"so_line", "is_so_line_edited"} <= set(lines._fields)
        _logger.info("pan_field_service branch: sales %s", "on" if cls.sales else "off")
        if not cls.sales:
            return
        cls.env["hr.employee"].create({"name": "Tess", "user_id": cls.tech_user.id})
        company = cls.env.company
        if not cls.env["account.journal"].search_count(
            [("type", "=", "sale"), ("company_id", "=", company.id)]
        ):
            cls.env["account.chart.template"].try_loading("generic_coa", company)
        cls.env.ref("pan_field_service.product_field_service_hour").list_price = 80
        service = cls.env["product.product"].create(
            {
                "name": "Service contract",
                "type": "service",
                "invoice_policy": "delivery",
                "service_type": "timesheet",
                "list_price": 90,
            }
        )
        cls.sale = cls.env["sale.order"].create(
            {
                "partner_id": cls.customer.id,
                "order_line": [(0, 0, {"product_id": service.id})],
            }
        )
        cls.sale.action_confirm()
        cls.project = cls.env["project.project"].create(
            {
                "name": "Contract visits",
                "allow_timesheets": True,
                "allow_billable": True,
                "partner_id": cls.customer.id,
            }
        )

    def work(self, order, start, stop):
        order = self.as_tech(order)
        with self.at(start):
            order.pan_action_start()
        with self.at(stop):
            order.pan_action_stop()

    def visit(self):
        order = self.order(person=self.tech, project_id=self.project.id)
        self.work(order, "2026-12-10 08:00:00", "2026-12-10 10:00:00")
        return order

    def test_the_sales_order_bills_them(self):
        if not self.sales:
            return
        self.project.sale_line_id = self.sale.order_line
        order = self.visit()
        order.action_complete()
        self.assertEqual(order.pan_timesheet_ids.so_line, self.sale.order_line)
        self.assertEqual(self.sale.order_line.qty_delivered, 2)
        self.assertFalse(order.pan_to_invoice)
        with self.assertRaisesRegex(UserError, "on a sales order"):
            order.pan_action_create_invoice()
        self.assertFalse(order.invoice_ids)

    def test_only_the_rest_is_offered(self):
        if not self.sales:
            return
        order = self.visit()
        self.work(order, "2026-12-10 11:00:00", "2026-12-10 11:30:00")
        order.pan_timesheet_ids.sorted("id")[0].so_line = self.sale.order_line
        order.action_complete()
        self.assertTrue(order.pan_to_invoice)
        order.pan_action_create_invoice()
        self.assertEqual(order.invoice_ids.invoice_line_ids.quantity, 0.5)

    def test_a_sales_order_later_does_not_take_billed_hours(self):
        if not self.sales:
            return
        order = self.visit()
        order.action_complete()
        order.pan_action_create_invoice()
        self.assertEqual(order.invoice_ids.invoice_line_ids.quantity, 2)
        self.project.sale_line_id = self.sale.order_line
        self.assertFalse(order.pan_timesheet_ids.so_line)
        self.assertEqual(self.sale.order_line.qty_delivered, 0)

    def test_hours_of_before_do_not_count(self):
        """A migrated order carries lines that are not in its Time worked."""
        if not self.sales:
            return
        self.project.sale_line_id = self.sale.order_line
        order = self.order(person=self.tech)
        self.env["account.analytic.line"].create(
            {
                "name": "Before",
                "project_id": self.project.id,
                "employee_id": self.tech_user.employee_id.id,
                "unit_amount": 5,
                "pan_fsm_order_id": order.id,
            }
        )
        self.work(order, "2026-12-10 08:00:00", "2026-12-10 10:00:00")
        order.action_complete()
        order.pan_action_create_invoice()
        self.assertEqual(order.invoice_ids.invoice_line_ids.quantity, 2)
