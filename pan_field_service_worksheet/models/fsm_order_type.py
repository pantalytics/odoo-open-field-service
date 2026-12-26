# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models

from .importing import is_import


class FSMOrderType(models.Model):
    _inherit = "fsm.order.type"

    pan_worksheet_template_ids = fields.Many2many(
        "pan.fsm.worksheet.template",
        "pan_fsm_order_type_worksheet_rel",
        "type_id",
        "template_id",
        string="Worksheets",
        help="A work order of this type gets these worksheets.",
    )

    def _pan_asks(self, company):
        """The templates an order of this type gets, in this company."""
        return self.sudo().pan_worksheet_template_ids.filtered(
            lambda t: t._pan_can_ask() and t.company_id <= company
        )

    def _pan_asked(self):
        """What each type asks. Compared before and after a change, this is what is new."""
        return {
            kind: kind.sudo().pan_worksheet_template_ids.filtered(
                lambda t: t._pan_can_ask()
            )
            for kind in self
        }

    def write(self, vals):
        if "pan_worksheet_template_ids" not in vals:
            return super().write(vals)
        before = self._pan_asked()
        res = super().write(vals)
        self._pan_ask_open_orders(before)
        return res

    def _pan_ask_open_orders(self, before):
        """Orders that were planned already get a new worksheet of their type too, as
        long as nobody started on them. One that is taken off a type stays."""
        if is_import(self.env):
            return 0
        new = []
        for kind, templates in self._pan_asked().items():
            added = templates - before.get(kind, templates.browse())
            if not added:
                continue
            orders = (
                self.env["fsm.order"]
                .sudo()
                .search(
                    [
                        ("type", "=", kind.id),
                        ("is_closed", "=", False),
                        ("pan_started_at", "=", False),
                        ("date_start", "=", False),
                        ("signed_on", "=", False),
                    ]
                )
            )
            for order in orders.filtered(lambda o: o._pan_is_not_begun()):
                asked = added.filtered(lambda t, c=order.company_id: t.company_id <= c)
                for template in asked - order.pan_worksheet_ids.template_id:
                    new.append({"order_id": order.id, "template_id": template.id})
        self.env["pan.fsm.worksheet"].sudo().create(new)
        count = len({vals["order_id"] for vals in new})
        if count:
            message = self.env._("Added to %s open work orders.", count)
            if count == 1:
                message = self.env._("Added to 1 open work order.")
            self.env.user._bus_send(
                "simple_notification", {"type": "info", "message": message}
            )
        return count
