# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import io
from datetime import datetime
from unittest.mock import patch

from lxml import etree
from PIL import Image, WebPImagePlugin

from odoo.exceptions import UserError

from .common import PNG, FieldServiceCase


def picture(kind, mode="RGBA"):
    data = io.BytesIO()
    if kind == "WEBP":
        Image.register_save(kind, WebPImagePlugin._save)
    Image.new(mode, (20, 10)).save(data, kind)
    return base64.b64encode(data.getvalue())


class TestFinish(FieldServiceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if "project_id" in cls.env["account.analytic.line"]._fields:
            cls.env["hr.employee"].create({"name": "Tess", "user_id": cls.tech_user.id})

    def started(self):
        order = self.as_tech(self.order(person=self.tech))
        with self.at("2026-12-10 08:00:00"):
            order.pan_action_start()
        return order

    def test_finish_needs_signature_and_name(self):
        order = self.started()
        with self.assertRaisesRegex(UserError, "sign"):
            order.pan_action_finish()
        with self.at("2026-12-10 09:00:00"):
            order.signature = PNG
        with self.assertRaisesRegex(UserError, "sign"):
            order.pan_action_finish()
        order.signed_by = "   "
        with self.assertRaisesRegex(UserError, "sign"):
            order.pan_action_finish()
        self.assertFalse(order.is_closed)

    def test_finish_closes_and_mails_the_report(self):
        order = self.started()
        order.resolution = "<p>Replaced the pump seal.</p>"
        order.pan_photo_ids = [(0, 0, {"name": "The old seal", "image_1920": PNG})]
        with self.at("2026-12-10 09:45:00"):
            order.write({"signature": PNG, "signed_by": "Ada Lovelace"})
            order.with_context(tracking_disable=False).pan_action_finish()
        self.assertEqual(
            order.stage_id, self.env.ref("fieldservice.fsm_stage_completed")
        )
        self.assertTrue(order.is_closed)
        # A running timer stops at Finish.
        self.assertFalse(order.pan_timer_running)
        self.assertAlmostEqual(order.pan_duration, 1.75)
        self.assertEqual(order.signed_on, datetime(2026, 12, 10, 9, 45))

        message = order.message_ids.filtered(lambda m: m.attachment_ids)[:1]
        self.assertTrue(message, "The report is posted on the order.")
        self.assertEqual(message.partner_ids, self.customer)
        self.assertEqual(message.message_type, "comment")
        self.assertIn("Ada Lovelace", message.body)
        self.assertEqual(message.attachment_ids.name, f"Work order {order.name}.pdf")
        mail = (
            self.env["mail.mail"].sudo().search([("mail_message_id", "=", message.id)])
        )
        self.assertTrue(mail, "The customer gets the report by mail.")
        self.assertIn(self.customer, mail.recipient_ids)
        self.assertEqual(mail.attachment_ids, message.attachment_ids)

    def test_report_holds_the_work(self):
        order = self.started()
        order.resolution = "<p>Replaced the pump seal.</p>"
        order.pan_photo_ids = [(0, 0, {"name": "The old seal", "image_1920": PNG})]
        with self.at("2026-12-10 09:30:00"):
            order.write({"signature": PNG, "signed_by": "Ada Lovelace"})
        html, _ = self.env["ir.actions.report"]._render_qweb_html(
            "pan_field_service.action_report_work_order", order.ids
        )
        html = html.decode()
        for text in (
            "Replaced the pump seal.",
            "The old seal",
            "Ada Lovelace",
            "01:30",
            order.name,
        ):
            self.assertIn(text, html)
        self.assertIn("o_pan_signature", html)

    def test_report_shows_every_photo(self):
        """Three a row: wkhtmltopdf does not wrap, the fourth fell off the page."""
        order = self.order(person=self.tech)
        order.pan_photo_ids = [
            (0, 0, {"name": f"Photo {i}", "image_1920": PNG}) for i in range(4)
        ]
        html, _ = self.env["ir.actions.report"]._render_qweb_html(
            "pan_field_service.action_report_work_order", order.ids
        )
        gallery = etree.HTML(html).xpath("//div[contains(@class, 'o_pan_photos')]")[0]
        rows = [len(row.xpath("./div")) for row in gallery.xpath("./div")]
        self.assertEqual(rows, [3, 1])

    def test_customer_without_email_is_told(self):
        self.customer.email = False
        order = self.started()
        with self.at("2026-12-10 09:00:00"):
            order.write({"signature": PNG, "signed_by": "Ada Lovelace"})
            order.pan_action_finish()
        message = order.message_ids.filtered(lambda m: m.attachment_ids)[:1]
        self.assertFalse(message.partner_ids)
        self.assertIn("no email address", message.body)

    def test_cannot_finish_twice(self):
        order = self.started()
        with self.at("2026-12-10 09:00:00"):
            order.write({"signature": PNG, "signed_by": "Ada Lovelace"})
            order.pan_action_finish()
        reports = order.sudo().pan_report_ids
        said = order.pan_action_finish()["params"]
        self.assertIn("already closed", said["message"])
        self.assertEqual(said["next"]["res_model"], "fsm.order")
        self.assertEqual(order.sudo().pan_report_ids, reports)

    def test_no_report_does_not_stop_finish(self):
        """wkhtmltopdf that crashes, with the customer at the door."""
        order = self.started()
        with self.at("2026-12-10 09:00:00"):
            order.write({"signature": PNG, "signed_by": "Ada Lovelace"})
            Report = self.env.registry["ir.actions.report"]
            with (
                patch.object(Report, "_render_qweb_pdf", side_effect=UserError("-11")),
                self.assertLogs("odoo.addons.pan_field_service", "ERROR"),
            ):
                order.pan_action_finish()
        self.assertTrue(order.is_closed)
        self.assertFalse(order.sudo().pan_report_ids)
        self.assertIn("nothing was mailed", order.message_ids[:1].body)

    def test_a_photo_the_report_cannot_draw(self):
        """wkhtmltopdf draws no WebP, and Odoo keeps a small one as it is."""
        order = self.order()
        photo = self.env["pan.fsm.photo"].create(
            {"order_id": order.id, "image_1920": PNG}
        )

        for value in (picture("WEBP"), picture("BMP", "RGB")):
            photo.image_1920 = value
            for size in ("image_1920", "image_128"):
                image = Image.open(io.BytesIO(base64.b64decode(photo[size])))
                self.assertEqual(image.format, "JPEG")
        with self.assertRaises(UserError):
            photo.image_1920 = picture("WEBP")[:40]
