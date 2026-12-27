# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import hashlib
import json
import re
from datetime import timedelta

from odoo import api, models
from odoo.addons.pan_field_service.models.fsm_order import STAGE_IN_PROGRESS
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain
from odoo.tools import html2plaintext
from odoo.tools.translate import code_translations

MODULE = "pan_field_service_offline"
DAYS_BEFORE = 7
DAYS_AHEAD = 7
MOST_ORDERS = 100
MOST_PHOTOS = 20
MOST_PRODUCTS = 500
# A text box has paragraphs. With more than that in it the notes are only added to.
PLAIN_TAGS = {"p", "br", "div", "span"}


def digest(value):
    text = json.dumps(value, default=str, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def iso(moment):
    return moment and moment.isoformat() + "Z"


def as_text(html):
    return html2plaintext(html or "").strip()


class FSMOrder(models.Model):
    """What a technician takes along: their own orders, read as themselves."""

    _inherit = "fsm.order"

    @api.model
    def _pan_offline_check_user(self):
        if not self.env.user._pan_offline_user():
            raise AccessError(self.env._("This page is for who works on work orders."))

    @api.model
    def _pan_offline_domain(self):
        """What is on My work today, and the days around it."""
        start, end = self._pan_today_bounds()
        near = Domain(
            "scheduled_date_start", ">=", start - timedelta(days=DAYS_BEFORE)
        ) & Domain("scheduled_date_start", "<", end + timedelta(days=DAYS_AHEAD))
        return (
            self._pan_my_work_domain()
            & Domain("is_closed", "=", False)
            & (near | Domain(self._pan_my_work_today_domain()))
        )

    @api.model
    def _pan_offline_data(self):
        self._pan_offline_check_user()
        orders = self.search(
            self._pan_offline_domain(),
            limit=MOST_ORDERS,
            order="scheduled_date_start, id",
        )
        lang = self.env["res.lang"]._get_data(code=self.env.lang or "en_US")
        return {
            "owner": self.env.user._pan_offline_owner(),
            "user": self.env.user.name,
            "lang": lang.code or "en_US",
            "decimal_point": lang.decimal_point or ".",
            "thousands_sep": lang.thousands_sep or "",
            "texts": self._pan_offline_texts(),
            "in_progress": self._pan_stage(STAGE_IN_PROGRESS).name or "",
            "orders": [order._pan_offline_order() for order in orders],
            **self._pan_offline_products(orders),
        }

    @api.model
    def _pan_offline_texts(self):
        """The words of the page in the language of the user."""
        found = code_translations.get_web_translations(MODULE, self.env.lang or "en_US")
        return {m["id"]: m["string"] for m in found["messages"] if m["string"]}

    @api.model
    def _pan_offline_products(self, orders):
        """A part of what there is: first what was used on the orders of this user, then
        by name."""
        Product = self.env["product.product"]
        companies = (orders.company_id or self.env.company).ids
        domain = Domain("sale_ok", "=", True) & Domain(
            "company_id", "in", [*companies, False]
        )
        used = self.env["pan.fsm.material"]._read_group(
            Domain("order_id", "any", self._pan_my_work_domain()),
            ["product_id"],
            ["__count"],
            order="__count DESC",
            limit=MOST_PRODUCTS // 2,
        )
        products = Product.browse([product.id for product, _count in used])
        products = products.filtered_domain(domain & Domain("active", "=", True))
        products |= Product.search(domain, limit=MOST_PRODUCTS, order="name, id")
        return {
            "products": [
                {
                    "id": product.id,
                    "name": product.display_name,
                    "uom": product.uom_id.name,
                    "company": product.company_id.id,
                }
                for product in products[:MOST_PRODUCTS]
            ],
            "products_in_all": Product.search_count(domain),
        }

    def _pan_offline_order(self):
        self.ensure_one()
        clock = self._pan_own_clock()
        others = self.sudo().pan_clock_ids.user_id - self.env.user
        photos = self.pan_photo_ids
        tags = {tag.lower() for tag in re.findall(r"<(\w+)", self.resolution or "")}
        return {
            "id": self.id,
            "name": self.name,
            "title": self.pan_title or "",
            "stage": self.stage_id.name,
            "company": self.company_id.id,
            "planned": iso(self.scheduled_date_start),
            "planned_end": iso(self.scheduled_date_end),
            "customer": self.pan_customer_id.name or "",
            "phone": self.pan_customer_phone or "",
            "location": self.location_id.display_name,
            "address": self.pan_address or "",
            "route": self.pan_maps_url or "",
            "request": as_text(self.description),
            "instructions": as_text(self.todo),
            "notes": as_text(self.resolution),
            "notes_rich": bool(tags - PLAIN_TAGS),
            "started": iso(self.pan_started_at),
            "stopped": iso(self.pan_stopped_at),
            "hours": self.pan_duration,
            "clock": iso(clock.started_at),
            "others": others.mapped("name"),
            "no_start": self._pan_offline_no_start(),
            "signed": self._pan_is_signed(),
            "signer": self.signed_by or "",
            "signed_on": iso(self.signed_on),
            "closed": self.is_closed,
            "materials": [
                {
                    "key": line.pan_key or f"id-{line.id:07d}",
                    "id": line.id,
                    "product": line.product_id.display_name,
                    "uom": line.uom_id.name,
                    "quantity": line.quantity,
                }
                for line in self.pan_material_ids
            ],
            "photos": [
                {
                    "key": photo.pan_key or f"id-{photo.id:07d}",
                    "name": photo.name or "",
                    "image": (photo.image_256 or b"").decode(),
                }
                for photo in photos[-MOST_PHOTOS:]
            ],
            "photos_in_all": len(photos),
            "worksheets": self._pan_offline_worksheets(),
            # What the technician knows, to see later what somebody else changed.
            "base": {
                "log": self.env["pan.fsm.offline.action"]._pan_last(self).id or 0,
                "parts": self._pan_offline_parts(),
            },
        }

    def _pan_offline_no_start(self):
        """Why Start will be refused, now that somebody can still do something about it."""
        if (
            self.sudo()
            .env["pan.fsm.clock"]
            .search_count([("user_id", "=", self.env.uid)], limit=1)
        ):
            return ""  # another order, and by then it can be stopped
        try:
            self._pan_check_can_start()
        except UserError as error:
            return str(error)
        return ""

    def _pan_offline_worksheets(self):
        """For the worksheets, when they are there."""
        return []

    def _pan_offline_parts(self):
        """What the customer signs for, in parts and as marks: two that differ were
        changed in between."""
        self.ensure_one()
        order = self.sudo()
        started = order.pan_started_at and order.date_start
        clocks = [(c.user_id.id, c.started_at) for c in order.pan_clock_ids]
        return {
            "customer": digest(order.location_id.id),
            "request": digest([order.pan_title or "", str(order.description or "")]),
            "notes": digest(str(order.resolution or "")),
            "time": digest([round(order.pan_duration, 4), started, clocks]),
            "materials": digest(
                [
                    (m.id, m.product_id.id, m.quantity, m.lot_name or "")
                    for m in order.pan_material_ids
                ]
            ),
            "photos": digest(order.pan_photo_ids.ids),
        }

    @api.model
    def _pan_offline_part_names(self):
        return {
            "customer": self.env._("Customer"),
            "request": self.env._("The request"),
            "notes": self.env._("What was done"),
            "time": self.env._("Time"),
            "materials": self.env._("Materials"),
            "photos": self.env._("Photos"),
        }
