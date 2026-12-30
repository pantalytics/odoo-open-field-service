# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""What OCA's code says, in Dutch.

i18n_extra gives OCA's screens their Dutch. A sentence in the code of a module Odoo
looks up in the files of that module only, and OCA has none. So what a planner runs
into is said here, in the same words, right before OCA would."""

from odoo import api, models
from odoo.exceptions import UserError, ValidationError


class FSMOrder(models.Model):
    _inherit = "fsm.order"

    def write(self, vals):
        done = self.env.ref("fieldservice.fsm_stage_completed", False)
        if (
            done
            and vals.get("stage_id") == done.id
            and not self.env.context.get("bypass_order_completed_stage")
        ):
            raise UserError(self.env._("Cannot move to completed from Kanban"))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_if_not_default_stage(self):
        if not all(order.can_unlink() for order in self):
            raise ValidationError(self.env._("You cannot delete this order."))

    def message_post(self, **kwargs):
        wizard = self.env.context.get("pan_sign_wizard")
        if wizard and kwargs.get("message_type") == "comment":
            kwargs["body"] = self.env._("Order signed by %s", self.signed_by)
        return super().message_post(**kwargs)
