# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.fields import Domain


class FSMOrder(models.Model):
    """A planner picks a customer. OCA asks for a service location, which most
    customers do not have yet: it follows from the customer, and is made when
    the order is saved. Imported after every other part of the order, so that
    what those check on a location holds for one that comes from here too.
    """

    _inherit = "fsm.order"

    pan_customer_id = fields.Many2one(
        "res.partner",
        string="Customer",
        compute="_compute_pan_customer_id",
        search="_search_pan_customer_id",
        compute_sudo=True,
        readonly=False,
    )
    pan_location_ids = fields.Many2many(
        "fsm.location",
        string="Locations of the customer",
        compute="_compute_pan_location_ids",
    )
    pan_choose_location = fields.Boolean(compute="_compute_pan_location_ids")

    @api.depends("location_id.owner_id")
    def _compute_pan_customer_id(self):
        for order in self:
            order.pan_customer_id = order.location_id.owner_id

    @api.model
    def _search_pan_customer_id(self, operator, value):
        # Who may read an order may not always read locations.
        return Domain("location_id", "any!", [("owner_id", operator, value)])

    @api.depends("pan_customer_id")
    def _compute_pan_location_ids(self):
        Location = self.env["fsm.location"]
        for order in self:
            customer = order.pan_customer_id
            locations = Location._pan_of_customer(customer) if customer else Location
            order.pan_location_ids = locations
            order.pan_choose_location = len(locations) > 1

    @api.onchange("pan_customer_id")
    def _onchange_pan_customer_id(self):
        locations = self.pan_location_ids._origin
        if self.location_id and self.location_id._origin in locations:
            return
        # Without a location the customer is what the planner picked.
        with self.env.protecting([self._fields["pan_customer_id"]], self):
            self.location_id = locations if len(locations) == 1 else False

    @api.model_create_multi
    def create(self, vals_list):
        new = self.browse()  # a copy is made on the order copied
        return super().create([new._pan_locate(vals) for vals in vals_list])

    def write(self, vals):
        return super().write(self._pan_locate(vals))

    def _pan_locate(self, vals):
        """``vals`` with the location of the customer in it, if it has none."""
        if "pan_customer_id" not in vals:
            return vals
        vals = dict(vals)
        customer = self.env["res.partner"].browse(vals.pop("pan_customer_id"))
        if vals.get("location_id") or not customer:
            return vals
        Location = self.env["fsm.location"]
        here = self.location_id
        if (
            "location_id" in vals
            or not here
            or here - Location._pan_of_customer(customer)
        ):
            vals["location_id"] = Location._pan_for_customer(customer).id
        return vals
