# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import api, fields, models


class PanFsmOfflineAction(models.Model):
    """What a phone did without a connection and is taken over, so that the same thing
    sent again does nothing. Nobody reads or writes it but the server."""

    _name = "pan.fsm.offline.action"
    _description = "Taken over from a phone"
    _order = "id"

    key = fields.Char(required=True)
    user_id = fields.Many2one(
        "res.users", required=True, index=True, ondelete="cascade"
    )
    device = fields.Char(required=True)
    order_id = fields.Many2one("fsm.order", index=True, ondelete="set null")
    kind = fields.Char(required=True)
    pressed_at = fields.Datetime(required=True)
    # What the technician knows of the order after it. See _pan_offline_foreign.
    known = fields.Json()

    _once = models.UniqueIndex("(user_id, key)", "This is taken over already.")

    @api.model
    def _pan_claim(self, order, action, moment):
        """A row for this action, or nothing when it was taken over before.

        With SQL: when the same is sent twice at one moment the second waits here for the
        first, and then Odoo does the second again, which finds the row."""
        self.env.cr.execute(
            """
            INSERT INTO pan_fsm_offline_action
                   (key, user_id, device, order_id, kind, pressed_at,
                    create_uid, write_uid, create_date, write_date)
            VALUES (%(key)s, %(uid)s, %(device)s, %(order)s, %(kind)s, %(at)s,
                    %(uid)s, %(uid)s, now() at time zone 'UTC', now() at time zone 'UTC')
            ON CONFLICT DO NOTHING
            RETURNING id
            """,
            {
                "key": action["key"],
                "uid": self.env.uid,
                "device": action["device"],
                "order": order.id,
                "kind": action["kind"],
                "at": moment,
            },
        )
        row = self.env.cr.fetchone()
        return self.sudo().browse(row and row[0])

    @api.model
    def _pan_is_taken(self, key):
        domain = [("user_id", "=", self.env.uid), ("key", "=", key)]
        return bool(self.sudo().search_count(domain, limit=1))

    @api.model
    def _pan_last(self, order, device=None, after=0, before=2**31):
        domain = [
            ("user_id", "=", self.env.uid),
            ("order_id", "=", order.id),
            ("id", ">", after),
            ("id", "<", before),
        ]
        if device:
            domain.append(("device", "=", device))
        return self.sudo().search(domain, order="id desc", limit=1)

    @api.autovacuum
    def _gc_old(self):
        # Three times as long as a phone may wait with sending.
        old = fields.Datetime.now() - timedelta(days=90)
        self.search([("create_date", "<", old)]).unlink()
