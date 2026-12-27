# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import Command, api, fields, models


class FSMOrder(models.Model):
    """A save that arrived while its answer got lost on a bad connection.

    The phone still has everything as not saved and sends it again: the
    material was billed twice, and what the customer had just signed was
    refused as a change under the signature. What is there already is not
    written again. Imported last: this has to look before the check of what is
    signed does.
    """

    _inherit = "fsm.order"

    def write(self, vals):
        if len(self) == 1:
            vals = self._pan_without_resent(vals)
        return super().write(vals)

    def _pan_without_resent(self, vals):
        vals = dict(vals)
        for name in self._pan_resent_fields() & set(vals):
            commands = [self._pan_not_twice(name, c) for c in vals.pop(name) or []]
            commands = [command for command in commands if command]
            if commands:
                vals[name] = commands
        # Only under a signature is writing the same value again a problem.
        # Taking the signature off is no such thing, also when its file is gone.
        if self._pan_is_signed() and vals.get("signature", True):
            vals = self._pan_changed(self, vals)
        return vals

    @api.model
    def _pan_resent_fields(self):
        """The lines somebody adds on a phone."""
        return {"pan_material_ids", "pan_photo_ids"}

    def _pan_not_twice(self, name, command):
        if command[0] != Command.CREATE or not command[2].get("pan_key"):
            return command
        there = self[name].filtered(lambda li: li.pan_key == command[2]["pan_key"])
        if not there:
            return command
        changed = self._pan_changed(there, command[2])
        return changed and Command.update(there.id, changed)

    @api.model
    def _pan_changed(self, record, vals):
        """The values that are not on the record yet."""
        return {
            name: value
            for name, value in vals.items()
            if not self._pan_is_there(record, name, value)
        }

    @api.model
    def _pan_is_there(self, record, name, value):
        field = record._fields.get(name)
        if field is None or field.type in ("one2many", "many2many"):
            return False
        record = record.with_context(bin_size=False)
        if value and isinstance(field, fields.Image):
            value = field._image_process(value, self.env)  # as it is kept
        kept = field.convert_to_cache(record[name], record)
        return field.convert_to_cache(value, record) == kept
