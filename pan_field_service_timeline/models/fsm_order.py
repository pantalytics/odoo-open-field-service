# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import Command, api, fields, models
from odoo.fields import Domain


class FSMOrder(models.Model):
    """Everybody on an order as one field: its lead (person_id) and who
    comes along (person_ids). The timeline has a row for each of them."""

    _inherit = "fsm.order"

    # Archived workers and those of another company too, or an order of theirs
    # looks unassigned.
    pan_worker_ids = fields.Many2many(
        "fsm.person",
        string="Workers",
        compute="_compute_pan_worker_ids",
        compute_sudo=True,
        search="_search_pan_worker_ids",
        readonly=False,
        context={"active_test": False},
    )
    pan_worker_names = fields.Char(
        string="Worker names", compute="_compute_pan_worker_ids", compute_sudo=True
    )

    @api.depends("person_id.name", "person_ids.name")
    def _compute_pan_worker_ids(self):
        for order in self.with_context(active_test=False):
            workers = order.person_id | order.person_ids
            order.pan_worker_ids = workers
            order.pan_worker_names = ", ".join(
                name for name in workers.mapped("name") if name
            )

    @api.model
    def _search_pan_worker_ids(self, operator, value):
        if operator in ("any", "any!"):
            return Domain("person_id", operator, value) | Domain(
                "person_ids", operator, value
            )
        if operator != "in":
            return NotImplemented
        ids = [id_ for id_ in value if id_]
        found = Domain("person_id", "in", ids) | Domain("person_ids", "in", ids)
        if len(ids) < len(value):  # False is among them: nobody
            found |= Domain("person_id", "=", False) & Domain("person_ids", "=", False)
        return found

    @api.model_create_multi
    def create(self, vals_list):
        new = self.browse()
        return super().create([new._pan_split_workers(vals) for vals in vals_list])

    def write(self, vals):
        if "pan_worker_ids" not in vals:
            return super().write(vals)
        for order in self:
            super(FSMOrder, order).write(order._pan_split_workers(vals))
        return True

    def _pan_split_workers(self, vals):
        """``vals`` with the lead and the others for everybody on the order.

        The lead stays when they are still on it. Otherwise who came in their
        place leads, or else the first of who is left.
        """
        if "pan_worker_ids" not in vals:
            return vals
        vals = dict(vals)
        order = self.sudo().with_context(active_test=False)
        before = order.person_id | order.person_ids
        field = self._fields["pan_worker_ids"]
        value = field.convert_to_cache(vals.pop("pan_worker_ids") or [], self)
        after = before.browse(id_ for id_ in value if id_)
        lead, helpers = order.person_id, order.person_ids
        if not lead or lead not in after:
            lead = (after - before)[:1] or after[:1]
        kept = helpers & after
        others = kept | (after - kept - lead)
        if order.person_id and order.person_id != lead and order.person_id in helpers:
            others |= lead  # where the lead is one of the workers too
        if lead != order.person_id:
            vals["person_id"] = lead.id
        if others != helpers:
            # Not a whole new list: a planner may not see everybody who is on it.
            vals["person_ids"] = [
                *(Command.unlink(worker.id) for worker in helpers - others),
                *(Command.link(worker.id) for worker in others - helpers),
            ]
        return vals
