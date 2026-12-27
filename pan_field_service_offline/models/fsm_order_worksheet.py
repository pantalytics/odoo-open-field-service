# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import math
from datetime import date

from odoo import models
from odoo.exceptions import UserError

from .fsm_order_data import digest, iso
from .fsm_order_take import Bad, is_id, is_text

PICTURES = ("photo", "signature")


def is_number(value):
    return value is False or (
        type(value) in (int, float) and math.isfinite(value) and abs(value) < 1e12
    )


def is_date(value):
    if value is False:
        return True
    try:
        return type(value) is str and bool(date.fromisoformat(value))
    except ValueError:
        return False


CHECKS = {
    "value_check": lambda v: v in ("yes", "no", False),
    "value_text": lambda v: v is False or is_text(v, 100000),
    "value_number": is_number,
    "number_filled": lambda v: type(v) is bool,
    "value_date": is_date,
    "choice_id": lambda v: v is False or is_id(v),
    "signature_name": lambda v: v is False or is_text(v, 200),
}


class FSMOrder(models.Model):
    """The worksheets of ``pan_field_service_worksheet``, which need not be there."""

    _inherit = "fsm.order"

    def _pan_has_worksheets(self):
        return "pan_worksheet_answer_ids" in self._fields

    def _pan_offline_worksheets(self):
        if not self._pan_has_worksheets():
            return super()._pan_offline_worksheets()
        return [
            {
                "id": sheet.id,
                "name": sheet.display_name,
                "answers": [self._pan_offline_answer(a) for a in sheet.answer_ids],
            }
            for sheet in self.pan_worksheet_ids
        ]

    def _pan_offline_answer(self, answer):
        names = "id name question_type required version value_check value_number number_filled has_lowest lowest has_highest highest key condition_key condition_values"
        return {
            **{name: answer[name] for name in names.split()},
            "help": answer.help or "",
            "unit": answer.unit or "",
            "limits": answer.limits or "",
            "value_text": answer.value_text or "",
            "value_date": answer.value_date and answer.value_date.isoformat(),
            "choice_id": answer.choice_id.id,
            "options": answer.options,
            "photo": (answer.photo_256 or b"").decode(),
            "signature": bool(answer.with_context(bin_size=True).signature),
            "signature_name": answer.signature_name or "",
            "signature_on": iso(answer.signature_on),
        }

    def _pan_offline_parts(self):
        parts = super()._pan_offline_parts()
        if self._pan_has_worksheets():
            answers = self.sudo().pan_worksheet_answer_ids
            parts["worksheets"] = digest([(a.id, a.version) for a in answers])
        return parts

    def _pan_offline_part_names(self):
        return {
            **super()._pan_offline_part_names(),
            "worksheets": self.env._("Worksheets"),
        }

    def _pan_offline_do_answer(self, data):
        """One question, with the version the technician started from."""
        if not self._pan_has_worksheets():
            raise Bad("no worksheets")
        values, version = data.get("values"), data.get("version")
        if type(values) is not dict or not values or not is_id(data.get("answer")):
            raise Bad("answer")
        if type(version) is not int:
            raise Bad("version")
        for name, value in values.items():
            if name in PICTURES:
                if value is not False:
                    self._pan_offline_picture(value)
            elif name not in CHECKS or not CHECKS[name](value):
                raise Bad(name)
        self._pan_check_open()
        answer = self.pan_worksheet_answer_ids.filtered(
            lambda a: a.id == data["answer"]
        )
        if not answer:
            raise UserError(self.env._("The office changed or removed this worksheet."))
        answer.write({**values, "version": version})

    def _pan_offline_theirs(self, kind, data, error):
        """What somebody else filled in meanwhile, to choose between the two."""
        if kind != "answer" or not self._pan_has_worksheets():
            return super()._pan_offline_theirs(kind, data, error)
        answer = self.pan_worksheet_answer_ids.filtered(
            lambda a: a.id == data.get("answer")
        )
        if not answer or not answer._pan_is_newer(data.get("version")):
            return None
        return {"text": answer._pan_text(), "version": answer.version}
