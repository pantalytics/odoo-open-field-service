# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.tools import SQL

QUOTATION_ACTION = "pan_field_service.action_sale_order_open_work_order"


class FSMOrder(models.Model):
    """The seams for Sales, without depending on it: a quotation for extra work
    that came up on a visit, and the subject of a work order that was sold (OCA
    fieldservice_sale makes those)."""

    _inherit = "fsm.order"

    # Not sale_id of fieldservice_sale: that one sold this work, and bills it.
    pan_quotation_ids = fields.Json(
        "Linked Quotations", copy=False, groups=fields.NO_ACCESS
    )
    pan_can_quote = fields.Boolean("Can Quote", compute="_compute_pan_quotations")
    pan_quotation_count = fields.Integer(
        "Quotations", compute="_compute_pan_quotations"
    )

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._pan_with_what_was_sold(v) for v in vals_list])

    @api.model
    def _pan_with_what_was_sold(self, vals):
        """OCA's order says for whom and where, and not what."""
        if vals.get("pan_title") or "sale_line_id" not in self._fields:
            return vals
        lines = self.env["sale.order.line"]
        if vals.get("sale_line_id"):
            lines = lines.browse(vals["sale_line_id"])
        elif vals.get("sale_id"):
            sale = self.env["sale.order"].browse(vals["sale_id"])
            lines = sale._filtered_access("read").order_line.filtered(
                lambda li: li.product_id.field_service_tracking == "sale"
            )
        lines = lines._filtered_access("read")
        if not lines:
            return vals
        vals = {**vals, "pan_title": ", ".join(lines.product_id.mapped("name"))}
        if len(lines) == 1 and not vals.get("description"):
            _name, _sep, more = (lines.name or "").partition("\n")
            vals["description"] = more.strip()
        return vals

    def _pan_quotations(self):
        """Those this user may see."""
        ids = [i for order in self.sudo() for i in order.pan_quotation_ids or []]
        return self.env["sale.order"].search([("id", "in", ids)], order="id")

    @api.depends_context("uid")
    @api.depends("pan_quotation_ids", "location_id")
    def _compute_pan_quotations(self):
        Sale = self.env.get("sale.order")
        reads = Sale is not None and Sale.has_access("read")
        makes = Sale is not None and Sale.has_access("create")
        for order in self:
            order.pan_can_quote = bool(makes and order.id and order.location_id)
            order.pan_quotation_count = (
                len(order._pan_quotations())
                if reads and order.sudo().pan_quotation_ids
                else 0
            )

    def pan_action_new_quotation(self):
        self.ensure_one()
        self.check_access("read")
        Sale = self.env["sale.order"].with_company(self.sudo().company_id)
        Sale.check_access("create")
        # Of two presses the database makes the second one start over.
        self.env.cr.execute("UPDATE fsm_order SET id = id WHERE id = %s", [self.id])
        # The one of a moment ago with nothing on it yet is the same one.
        sale = self._pan_quotations().filtered(
            lambda s: (
                s.state == "draft"
                and not s.order_line
                and s.create_uid == self.env.user
            )
        )[-1:]
        if not sale:
            sale = Sale.create(self._pan_quotation_values())
            order = self.sudo()
            order.pan_quotation_ids = [*(order.pan_quotation_ids or []), sale.id]
            sale.message_post_with_source(
                "mail.message_origin_link",
                render_values={"self": sale, "origin": self},
                subtype_xmlid="mail.mt_note",
            )
        return self._pan_open_quotations(sale)

    def _pan_quotation_values(self):
        order = self.sudo()
        location = order.location_id
        values = {
            "partner_id": location.owner_id.id,
            "partner_shipping_id": location.partner_id.id,
            "origin": order.name,
            "company_id": (order.company_id or self.env.company).id,
        }
        if "fsm_location_id" in self.env["sale.order"]._fields:
            values["fsm_location_id"] = location.id  # OCA fieldservice_sale
        return values

    def pan_action_view_quotations(self):
        self.ensure_one()
        self.check_access("read")
        return self._pan_open_quotations(self._pan_quotations())

    def _pan_open_quotations(self, sales):
        action = {
            "type": "ir.actions.act_window",
            "name": self.env._("Quotations"),
            "res_model": "sale.order",
            "views": [(False, "list"), (False, "form")],
            "domain": [("id", "in", sales.ids)],
            "context": {"create": False},
        }
        if len(sales) == 1:
            action |= {"views": [(False, "form")], "res_id": sales.id}
        return action

    # The other way: Work Order in the Actions menu of the sales order

    def _register_hook(self):
        super()._register_hook()
        if self._pan_may_add_actions():
            self._pan_sync_sale_action()

    @api.model
    def _pan_sync_sale_action(self):
        return self._pan_sync_action(
            "sale.order",
            QUOTATION_ACTION,
            {
                "name": "Work Order",
                "binding_view_types": "form",
                "code": "action = env['fsm.order'].pan_open_of_sale(record)",
                "group_ids": [(4, self.env.ref("fieldservice.group_fsm_user_own").id)],
            },
        )

    @api.model
    def pan_open_of_sale(self, sale):
        """The work order a quotation was made on, or that its sale made."""
        sale.check_access("read")
        self.flush_model(["pan_quotation_ids"])
        self.env.cr.execute(
            SQL(
                "SELECT id FROM fsm_order WHERE pan_quotation_ids @> %s::jsonb",
                f"[{int(sale.id)}]",
            )
        )
        orders = self.search([("id", "in", [row[0] for row in self.env.cr.fetchall()])])
        if "fsm_order_ids" in sale._fields:
            orders |= sale.fsm_order_ids._filtered_access("read")
        if not orders:
            return self._pan_say(
                self.env._("There is no work order of yours with this.")
            )
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "fieldservice.action_fsm_operation_order"
        )
        if len(orders) == 1:
            return {**action, "views": [(False, "form")], "res_id": orders.id}
        return {**action, "domain": [("id", "in", orders.ids)]}
