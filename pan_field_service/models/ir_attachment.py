# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models


class IrAttachment(models.Model):
    """The files of a signed work order are signed as well: the signature, the
    photos and the report. A file somebody adds in the chatter is not."""

    _inherit = "ir.attachment"

    @api.model_create_multi
    def create(self, vals_list):
        attachments = super().create(vals_list)
        attachments._pan_check_signed_files()
        return attachments

    def write(self, vals):
        if set(vals) == {"access_token"}:
            return super().write(vals)  # a link to the file, not the file
        orders = self._pan_check_signed_files()
        res = super().write(vals)
        # On the order it went to as well.
        self._pan_note_files(orders | self._pan_check_signed_files())
        return res

    def unlink(self):
        self._pan_note_files(self._pan_check_signed_files())
        return super().unlink()

    def _delete_and_notify(self, message=None):
        # The chatter deletes as superuser, for whoever pressed the button.
        if self.env.su:
            attachments = self.sudo(False)
            attachments._pan_note_files(attachments._pan_check_signed_files())
        return super()._delete_and_notify(message)

    @api.model
    def _pan_signed_models(self):
        """What hangs on an order, by its ``order_id``, and is signed with it."""
        return {"pan.fsm.photo", "pan.fsm.material"}

    def _pan_check_signed_files(self):
        """Refuse, or return the orders whose files the office changes."""
        orders = self.env["fsm.order"]
        if self.env.su:
            return orders
        loose = []
        for attachment in self.sudo():
            model, res_id = attachment.res_model, attachment.res_id
            if not res_id:
                continue
            if model == "fsm.order" and attachment.res_field:
                orders |= orders.browse(res_id)
            elif model == "fsm.order":
                loose.append(attachment.id)
            elif model in self._pan_signed_models():
                record = self.env[model].sudo().browse(res_id).exists()
                orders |= record.order_id.with_env(self.env)
        if loose:
            reports = orders.sudo().search([("pan_report_ids", "in", loose)])
            orders |= reports.with_env(self.env)
        orders = orders.exists()
        orders._pan_check_not_signed_off()
        return orders

    def _pan_note_files(self, orders):
        names = ", ".join(self.sudo().mapped("name"))
        for order in orders.filtered(lambda o: o.sudo()._pan_is_done()):
            order._pan_note(self.env._("Files changed or deleted: %s", names))
