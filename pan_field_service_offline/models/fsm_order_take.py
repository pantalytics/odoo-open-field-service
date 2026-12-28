# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import binascii
import math
import re
from datetime import timedelta

from PIL import Image

from odoo import Command, api, fields, models
from odoo.addons.pan_field_service.models.images import printable
from odoo.exceptions import UserError
from odoo.tools import float_compare, plaintext2html

from .fsm_order_data import as_text
from .pressed import real_moment

MOST_PICTURE = 8 * 1024 * 1024
KEY = re.compile(r"[\w-]{8,64}", re.ASCII)
LATE = timedelta(minutes=5)


class Bad(ValueError):
    """Not something our page sends."""


class Changed(UserError):
    """Somebody else changed the same: there is a choice between the two."""


def is_text(value, most):
    return type(value) is str and len(value) <= most and "\x00" not in value


def is_id(value):
    return type(value) is int and 0 < value < 2**31


def is_quantity(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value < 1e9


def is_key(value):
    return type(value) is str and bool(KEY.fullmatch(value))


def picked(data, name, check):
    value = data.get(name)
    if not check(value):
        raise Bad(name)
    return value


class FSMOrder(models.Model):
    """What a phone did without a connection, one action at a time.

    Every action goes through the button or the save of the normal screen, as the user who
    did it. So what is refused there is refused here, and the phone keeps it."""

    _inherit = "fsm.order"

    @api.model
    def _pan_offline_take(self, action):
        """``done``, or ``refused`` with the reason. Nothing is left of what is refused."""
        self._pan_offline_check_user()
        try:
            order_id, data = self._pan_offline_read(action)
        except Bad:
            return {"refused": self.env._("The server cannot read this.")}
        if self.env["pan.fsm.offline.action"]._pan_is_taken(action["key"]):
            return {"done": True}
        order = self.search(
            self._pan_my_work_domain() & fields.Domain("id", "=", order_id)
        )
        if not order:
            text = self.env._("This work order is not yours any more. Ask the office.")
            return {"refused": text, "gone": True}
        now = fields.Datetime.now()
        try:
            moment = real_moment(action["at"], action["sent"], now)
            if data.get("stopped_at"):
                stopped = real_moment(data["stopped_at"], action["sent"], now)
                data = {**data, "stopped_at": stopped}
                moment = stopped and moment
        except ValueError:
            return {"refused": self.env._("The server cannot read this.")}
        if not moment:
            text = self.env._(
                "This is more than 30 days old, or the clock of the phone was changed. Ask the office."
            )
            return {"refused": text}
        order = order.with_company(order.company_id)._pan_pressed_at(moment)
        try:
            with self.env.cr.savepoint():
                claimed = self.env["pan.fsm.offline.action"]._pan_claim(
                    order, action, moment
                )
                if claimed:
                    claimed.known = order._pan_offline_do(action, data, claimed)
        except Bad:
            return {"refused": self.env._("The server cannot read this.")}
        except UserError as error:
            answer = {"refused": str(error)}
            theirs = order._pan_offline_theirs(action["kind"], data, error)
            return {**answer, "theirs": theirs} if theirs else answer
        return {"done": True}

    @api.model
    def _pan_offline_read(self, action):
        if type(action) is not dict or type(action.get("data")) is not dict:
            raise Bad("action")
        for name in ("key", "device"):
            picked(action, name, is_key)
        base = action.get("base")
        if type(base) is not dict or type(base.get("log")) is not int:
            raise Bad("base")
        parts = base.get("parts")
        if type(parts) is not dict or not 0 <= base["log"] < 2**31:
            raise Bad("base")
        if type(action.get("kind")) is not str or not hasattr(
            self, f"_pan_offline_do_{action['kind']}"
        ):
            raise Bad("kind")
        return picked(action, "order", is_id), action["data"]

    def _pan_offline_do(self, action, data, claimed):
        """Do it, and return what the technician knows of the order after it.

        ``known`` are the marks of what was on the phone, and after that of what each
        action made of it. A part that differs was changed by somebody else, and stays
        different until the phone has read the order again."""
        kind, base = action["kind"], action["base"]
        last = self.env["pan.fsm.offline.action"]._pan_last(
            self, action["device"], after=base["log"], before=claimed.id
        )
        known = last.known or base["parts"]
        before = self._pan_offline_parts()
        foreign = [part for part in before if before[part] != known.get(part)]
        order = self.with_context(pan_offline_foreign=tuple(foreign))
        getattr(order, f"_pan_offline_do_{kind}")(data)
        if kind == "notes":
            foreign = [part for part in foreign if part != "notes"]
        # Read again as anybody would: what was written may not be flushed yet.
        self.env.flush_all()
        after = self._pan_offline_parts()
        return {
            part: known.get(part) if part in foreign else mark
            for part, mark in after.items()
        }

    def _pan_offline_theirs(self, kind, data, error):
        """What somebody else made of it meanwhile, when there is a choice."""
        if not isinstance(error, Changed):
            return None
        mark = self._pan_offline_parts()["notes"]
        return {"text": as_text(self.resolution), "read": mark}

    @api.model
    def _pan_offline_picture(self, value):
        """A JPEG, PNG or WebP that is whole."""
        if type(value) is not str or not value or len(value) > MOST_PICTURE * 4 / 3:
            raise UserError(self.env._("This photo cannot be used."))
        try:
            base64.b64decode(value, validate=True)
            printable(value)
        except (
            binascii.Error,
            OSError,
            ValueError,
            SyntaxError,
            Image.DecompressionBombError,
        ) as error:
            raise UserError(self.env._("This photo cannot be used.")) from error
        return value

    def _pan_offline_confirm(self, answer, data):
        """A button answers with a question, with a message, or it is done."""
        if type(answer) is not dict:
            return
        if answer.get("res_model") == "pan.fsm.finish":
            asked = self.env["pan.fsm.finish"].browse(answer["res_id"])
            values = {}
            if data.get("stopped_at"):
                values["stopped_at"] = data["stopped_at"]
            if data.get("reason") is not None:
                values["reason"] = picked(data, "reason", lambda v: is_text(v, 2000))
            asked.write(values)
            self._pan_offline_confirm(asked.action_confirm(), {})
        elif answer.get("params", {}).get("type") == "warning":
            raise UserError(answer["params"]["message"])

    # The actions

    def _pan_offline_do_start(self, data):
        self._pan_offline_start()

    def _pan_offline_do_stop(self, data):
        had = self._pan_own_clock()
        order = self._pan_offline_check_stop(data)
        if not had or order._pan_own_clock():
            order._pan_offline_confirm(order.pan_action_stop(), data)

    def _pan_offline_do_notes(self, data):
        text = picked(data, "text", lambda v: is_text(v, 100000)).strip()
        self._pan_check_open()
        mark = self._pan_offline_parts()["notes"]
        if "notes" in self.env.context["pan_offline_foreign"] and mark != data.get(
            "read"
        ):
            raise Changed(self.env._("Somebody else changed What was done."))
        html = plaintext2html(text) if text else False
        if data.get("add"):
            # There is more in it than a text box shows: that stays.
            html = (self.resolution or "") + (html or "")
        self.write({"resolution": html})

    def _pan_offline_do_material(self, data):
        key = picked(data, "line", is_key)
        product_id = picked(data, "product", is_id)
        quantity = picked(data, "quantity", is_quantity)
        self._pan_check_open()
        product = self.env["product.product"].search(
            [("id", "=", product_id), ("sale_ok", "=", True)]
        )
        if not product:
            raise UserError(self.env._("This product is not sold any more."))
        line = {"pan_key": key, "product_id": product.id, "quantity": quantity}
        self.write({"pan_material_ids": [Command.create(line)]})

    def _pan_offline_line(self, data):
        """A line the technician saw, as they saw it."""
        key, was = picked(data, "line", is_key), picked(data, "was", is_quantity)
        self._pan_check_open()
        line = self.pan_material_ids.filtered(
            lambda m: key in (m.pan_key, f"id-{m.id:07d}")
        )
        if len(line) != 1:
            raise UserError(self.env._("Somebody else took this material away."))
        if float_compare(line.quantity, was, precision_digits=6):
            raise UserError(self.env._("Somebody else changed how many there are."))
        return line

    def _pan_offline_do_quantity(self, data):
        quantity = picked(data, "quantity", is_quantity)
        line = self._pan_offline_line(data)
        self.write(
            {"pan_material_ids": [Command.update(line.id, {"quantity": quantity})]}
        )

    def _pan_offline_do_remove(self, data):
        line = self._pan_offline_line(data)
        self.write({"pan_material_ids": [Command.delete(line.id)]})

    def _pan_offline_do_photo(self, data):
        photo = {
            "pan_key": picked(data, "line", is_key),
            "name": picked(data, "name", lambda v: is_text(v, 200)),
            "image_1920": self._pan_offline_picture(data.get("image")),
        }
        self._pan_check_open()
        self.write({"pan_photo_ids": [Command.create(photo)]})

    def _pan_offline_do_sign(self, data):
        name = picked(data, "name", lambda v: is_text(v, 200)).strip()
        picture = self._pan_offline_picture(data.get("signature"))
        if not name:
            raise UserError(self.env._("Fill in the customer's name."))
        self._pan_check_open()
        changed = self.env.context["pan_offline_foreign"]
        if changed:
            names = self._pan_offline_part_names()
            raise UserError(
                self.env._(
                    "Somebody else changed this work order: %s. The customer did not see that. Let them sign again.",
                    ", ".join(names[part] for part in changed),
                )
            )
        order = self._pan_offline_check_stop(data)
        order._pan_offline_check_others()
        order._pan_offline_confirm(order.pan_action_sign(), data)
        order.write({"signature": picture, "signed_by": name})
        now = fields.Datetime.now()
        if now - order._pan_moment() > LATE:
            order._pan_note(
                self.env._(
                    "%(name)s signed on the phone on %(signed)s, without a connection. It came in on %(received)s.",
                    name=name,
                    signed=self._pan_format(order._pan_moment()),
                    received=self._pan_format(now),
                )
            )

    def _pan_offline_do_unsign(self, data):
        self.pan_action_remove_signature()

    def _pan_offline_do_finish(self, data):
        self._pan_offline_confirm(self.pan_action_finish(), data)

    def _pan_offline_do_unsigned(self, data):
        self._pan_check_open()
        order = self._pan_offline_check_stop(data)
        order._pan_offline_check_others()
        order._pan_offline_confirm(order.pan_action_finish_unsigned(), data)

    def _pan_offline_do_cant_do(self, data):
        self._pan_check_open()
        order = self._pan_offline_check_stop(data)
        order._pan_offline_confirm(order.pan_action_cant_do(), data)
