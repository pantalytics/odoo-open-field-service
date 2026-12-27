# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import io
from datetime import timedelta
from unittest.mock import patch

from PIL import Image

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import PNG
from .test_portal import PortalCase

_other = io.BytesIO()
Image.new("RGB", (2, 1), "navy").save(_other, "PNG")
OTHER_PNG = base64.b64encode(_other.getvalue())
SVG = "PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciLz4="


@tagged("post_install", "-at_install")
class TestSignOnline(PortalCase):
    def test_sign_with_the_link(self):
        order = self.asked()
        page = self.get(self.link(order))
        self.assertIn("Replaced the valve", page)
        self.assertIn("To sign", page)
        said = self.sign(self.sign_url(self.link(order)))
        self.assertTrue(said["force_refresh"])
        self.assertIn("message=signed", said["redirect_url"])
        self.assertEqual(order.signed_by, "Ada Lovelace")
        self.assertTrue(order.signature and order.signed_on)
        page = self.get(said["redirect_url"])
        for word in ("Your signature is saved", "Ada Lovelace", "Done"):
            self.assertIn(word, page)
        # The customer has the report, from the technician who asked.
        sent = order.sudo().pan_report_ids
        self.assertEqual(len(sent), 1)
        mail = order.message_ids.filtered(lambda m: sent & m.attachment_ids)
        self.assertEqual(mail.author_id, self.tech_user.partner_id)
        self.assertIn(self.customer, mail.partner_ids)
        self.assertFalse(order.message_ids.filtered(lambda m: "nothing" in m.body))
        # Signed is signed, as on the phone.
        with self.assertRaisesRegex(UserError, "Ask the office"):
            order.with_user(self.tech_user).resolution = "<p>More</p>"

    def test_sign_when_signed_in(self):
        order = self.asked()
        self.authenticate("bert", "bert")
        url = f"/my/work_orders/{order.id}"
        self.assertNotIn("access_token", self.sign_url(url).split("token=")[0])
        said = self.sign(self.sign_url(url), name="Bert")
        self.assertNotIn(order.sudo().pan_portal_token, said["redirect_url"])
        self.assertEqual(order.signed_by, "Bert")

    def test_opening_the_link_changes_nothing(self):
        order = self.asked()
        self.env.flush_all()
        before = order.sudo().read()[0], len(order.message_ids)
        for path in (self.link(order), self.link(order).replace("?", "/pdf?")):
            self.assertEqual(self.url_open(path).status_code, 200)
            self.assertEqual(self.url_open(path, method="HEAD").status_code, 200)
        self.url_open(self.link(order).replace("?", "/sign?"))
        self.env.invalidate_all()
        self.assertEqual((order.sudo().read()[0], len(order.message_ids)), before)

    def test_a_wrong_token(self):
        order, other = self.asked(), self.asked()
        page = f"/my/work_orders/{order.id}?access_token="
        for token in ("x", "False", "é", other.sudo().pan_portal_token):
            self.assertIn("does not work", self.get(page + token, status=404))
            self.assertIn(
                "does not work",
                self.sign(f"/my/work_orders/{order.id}/sign?access_token={token}")[
                    "error"
                ],
            )
        self.get("/my/work_orders/999999999?access_token=x", status=404)
        never = self.done()  # no link was ever made
        self.get(f"/my/work_orders/{never.id}?access_token=False", status=404)
        self.assertFalse(order.signature)

    def test_signed_twice(self):
        """Two people had the page open."""
        order = self.asked()
        url = self.sign_url(self.link(order))
        self.sign(url, name="First")
        self.assertIn("message=already", self.sign(url, name="Second")["redirect_url"])
        self.assertEqual(order.signed_by, "First")
        self.assertEqual(len(order.sudo().pan_report_ids), 1)

    def test_the_office_after_the_customer(self):
        """The dialog to sign was open at the office while the customer signed at home."""
        order = self.asked()
        self.sign(self.sign_url(self.link(order)))
        self.assertTrue(order.is_closed and order.signature)
        office = order.with_user(self.env.ref("base.user_admin"))
        with self.assertRaisesRegex(UserError, "is signed already"):
            office.pan_action_sign_office()
        with self.assertRaisesRegex(UserError, "is signed already"):
            office.write({"signature": OTHER_PNG, "signed_by": "Somebody else"})
        self.assertEqual(order.signed_by, "Ada Lovelace")

    def test_changed_while_they_read(self):
        product = self.env["product.product"].create({"name": "Valve"})
        order = self.asked()
        for what, change in (
            ("notes", {"resolution": "<p>Replaced the pump</p>"}),
            ("time", {"pan_duration": 7.0}),
            ("photo", {"pan_photo_ids": [(0, 0, {"image_1920": PNG})]}),
            ("material", {"pan_material_ids": [(0, 0, {"product_id": product.id})]}),
        ):
            with self.subTest(what):
                url = self.sign_url(self.link(order))
                order.write(change)
                said = self.sign(url)
                self.assertIn("message=changed", said["redirect_url"])
                self.assertFalse(order.signature)
                self.assertIn("Read it again", self.get(said["redirect_url"]))
        self.sign(self.sign_url(self.link(order)))
        self.assertTrue(order.signature)
        # Without saying what they read.
        order = self.asked()
        url = self.sign_url(self.link(order))
        self.sign(url.split("?")[0] + f"?access_token={order.sudo().pan_portal_token}")
        self.assertFalse(order.signature)

    def test_the_link_ends(self):
        def cancel(order):
            order.action_cancel()
            order.write({"stage_id": self.env.ref("fieldservice.fsm_stage_new").id})
            order.action_complete()

        def other_owner(order):
            order.location_id.owner_id = self.stranger.partner_id

        def other_contact(order):
            order.location_id.contact_id = self.stranger.partner_id

        def other_location(order):
            order.location_id = self.location.copy(
                {"name": "Elsewhere", "owner_id": self.stranger.partner_id.id}
            )

        def delete(order):
            self.env.cr.execute("DELETE FROM fsm_order WHERE id = %s", [order.id])
            self.env.invalidate_all()

        for end in (cancel, other_owner, other_contact, other_location, delete):
            with self.subTest(end.__name__):
                location = self.location.copy({"name": end.__name__})
                order = self.asked(location_id=location.id)
                link, url = self.link(order), self.sign_url(self.link(order))
                end(order)
                self.assertIn("does not work", self.get(link, status=404))
                self.assertIn("does not work", self.sign(url)["error"])

    def test_opened_again(self):
        """No work is signed that goes on."""
        order = self.asked()
        url = self.sign_url(self.link(order))
        order.stage_id = self.env.ref("pan_field_service.fsm_stage_in_progress")
        self.assertNotIn("Replaced the valve", self.get(self.link(order)))
        self.assertIn("message=already", self.sign(url)["redirect_url"])
        self.assertFalse(order.signature)

    def test_what_is_no_signature(self):
        order = self.asked()
        url = self.sign_url(self.link(order))
        for name, signature in (
            ("", PNG.decode()),
            ("   ", PNG.decode()),
            ("x" * 101, PNG.decode()),
            (["Ada"], PNG.decode()),
            ("Ada", ""),
            ("Ada", None),
            ("Ada", "no base64 !"),
            ("Ada", "aGVsbG8="),
            ("Ada", SVG),
        ):
            with self.subTest(name=name, signature=signature):
                self.assertTrue(self.sign(url, name, signature)["error"])
                self.assertFalse(order.signature or order.signed_on)

    def test_a_name_is_text(self):
        order = self.asked()
        said = self.sign(self.sign_url(self.link(order)), name="<b>Ada</b>")
        self.assertIn("&lt;b&gt;Ada", self.url_open(said["redirect_url"]).text)
        self.assertFalse(order.message_ids.filtered(lambda m: "<b>Ada" in m.body))

    def test_no_pdf_no_problem(self):
        order = self.asked()
        url = self.sign_url(self.link(order))
        with (
            patch.object(
                type(self.env["ir.actions.report"]),
                "_render_qweb_pdf",
                side_effect=UserError("no wkhtmltopdf"),
            ),
            self.assertLogs("odoo.addons.pan_field_service", "ERROR"),
        ):
            self.sign(url)
        self.assertTrue(order.signature)

    def test_who_asked_left(self):
        order = self.asked()
        self.tech_user.active = False
        self.sign(self.sign_url(self.link(order)))
        self.assertTrue(order.signature)

    def test_ask_once(self):
        order = self.done()
        mine = order.with_user(self.tech_user)
        for _again in range(2):
            self.assertIn(
                "asked to sign", mine.pan_action_ask_signature()["params"]["message"]
            )
        self.assertEqual(self.mails(order), 1)
        token = order.sudo().pan_portal_token
        order.sudo().pan_sign_asked_on -= timedelta(minutes=5)
        mine.pan_action_ask_signature()
        self.assertEqual(self.mails(order), 2)
        self.assertEqual(order.sudo().pan_portal_token, token)

    def mails(self, order):
        return len(order.message_ids.filtered(lambda m: "sign it online" in m.body))

    def test_when_not_to_ask(self):
        order = self.order(person=self.tech)
        with self.assertRaisesRegex(UserError, "Finish"):
            order.with_user(self.tech_user).pan_action_ask_signature()
        order = self.done()
        order.signature = PNG
        said = order.with_user(self.tech_user).pan_action_ask_signature()
        self.assertIn("signed already", said["params"]["message"])
        self.customer.email = False
        order = self.done()
        said = order.with_user(self.tech_user).pan_action_ask_signature()
        self.assertIn("no email address", said["params"]["message"])
        self.assertFalse(order.pan_sign_asked_on)

    def test_finish_and_ask(self):
        order = self.order(person=self.tech)
        mine = order.with_user(self.tech_user)
        action = mine.pan_action_finish_unsigned()
        wizard = mine.env["pan.fsm.finish"].browse(action["res_id"])
        self.assertIn("ada@customer.example.com", wizard.send_to)
        wizard.ask_customer = True
        wizard.action_confirm()
        self.assertTrue(order.is_closed and order.pan_sign_asked_on)
        self.assertFalse(order.sudo().pan_report_ids, "that comes when it is signed")
        self.sign(self.sign_url(self.link(order)))
        self.assertTrue(order.signature)
        self.assertFalse(order.pan_unsigned_reason)

    def test_finish_and_ask_without_an_address(self):
        self.customer.email = False
        order = self.order(person=self.tech)
        mine = order.with_user(self.tech_user)
        action = mine.pan_action_finish_unsigned()
        wizard = mine.env["pan.fsm.finish"].browse(action["res_id"])
        wizard.ask_customer = True
        with self.assertRaisesRegex(UserError, "no email address"):
            wizard.action_confirm()
        self.assertFalse(order.is_closed)

    def test_the_link_is_in_the_mail_alone(self):
        self.location.contact_id = self.contact
        order = self.done()
        order.message_subscribe(self.other_user.partner_id.ids)
        order.with_user(self.tech_user).pan_action_ask_signature()
        token = order.sudo().pan_portal_token
        mails = self.env["mail.mail"].search(
            [("model", "=", "fsm.order"), ("res_id", "=", order.id)]
        )
        with_link = mails.filtered(lambda m: token in m.body_html)
        self.assertEqual(with_link.recipient_ids, self.contact)
        self.assertIn(f"/my/work_orders/{order.id}?", with_link.body_html)
        # For the customer it is no note between colleagues.
        self.assertNotIn("Internal communication", with_link.body_html)

    def test_a_copy_is_not_asked(self):
        order = self.asked()
        new = order.copy().sudo()
        self.assertFalse(new.pan_portal_token or new.pan_sign_asked_on)
        self.assertTrue(fields.Datetime.now() >= order.pan_sign_asked_on)
