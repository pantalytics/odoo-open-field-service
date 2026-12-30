# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from lxml import etree

from odoo.tests import Form

from .common import PNG, FieldServiceCase


class TestViews(FieldServiceCase):
    """The phone screens load and work without a browser."""

    def test_mobile_views_render(self):
        form = self.env.ref("pan_field_service.fsm_order_form_mobile")
        kanban = self.env.ref("pan_field_service.fsm_order_kanban_today")
        Order = self.env["fsm.order"].with_user(self.tech_user)
        result = Order.get_views([(kanban.id, "kanban"), (form.id, "form")])
        arch = etree.fromstring(result["views"]["form"]["arch"])
        buttons = {b.get("name") for b in arch.iter("button")}
        self.assertTrue(
            {
                "pan_action_start",
                "pan_action_stop",
                "pan_action_sign",
                "pan_action_finish",
            }
            <= buttons
        )
        signature = arch.xpath("//field[@name='signature']")[0]
        self.assertEqual(signature.get("widget"), "pan_signature")
        self.assertTrue(
            arch.xpath("//field[@name='pan_customer_phone'][@widget='phone']")
        )
        self.assertTrue(arch.xpath("//field[@name='pan_maps_url'][@widget='url']"))
        self.assertIn("kanban", result["views"])

    def test_technician_works_through_the_mobile_form(self):
        order = self.order(person=self.tech)
        view = self.env.ref("pan_field_service.fsm_order_form_mobile")
        with Form(self.as_tech(order), view=view) as f:
            f.resolution = "<p>Cleaned the filter.</p>"
            f.signed_by = "Ada Lovelace"
            f.signature = PNG
        self.assertEqual(order.signed_by, "Ada Lovelace")
        self.assertTrue(order.signature)
        self.assertIn("Cleaned the filter.", order.resolution)

    def test_office_form_renders(self):
        result = self.env["fsm.order"].get_views([(False, "form")])
        arch = etree.fromstring(result["views"]["form"]["arch"])
        self.assertTrue(arch.xpath("//button[@name='pan_action_create_invoice']"))
        self.assertTrue(arch.xpath("//field[@name='pan_photo_ids']"))

    def test_the_office_signs_for_the_time(self):
        order = self.order(person=self.tech, pan_duration=0)
        order.pan_duration = 1.5
        action = order.pan_action_sign_office()
        wizard = self.env[action["res_model"]].with_context(**action["context"])
        with Form(wizard) as form:
            self.assertEqual(form.pan_duration, 1.5)
            form.signed_by = "Ada"
            form.signature = PNG
        form.record.action_sign()
        self.assertTrue(order.pan_signed)
