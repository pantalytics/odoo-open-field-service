# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.tools.sql import table_exists


def migrate(cr, version):
    """Nobody works on an order whose clock went with its user. And the
    deliveries of 19.0.1.6.0 are found by the number of their order."""
    cr.execute(
        """
        UPDATE fsm_order o
           SET pan_timer_running = false, pan_started_by_id = NULL
         WHERE pan_timer_running
           AND NOT EXISTS (SELECT 1 FROM pan_fsm_clock c WHERE c.order_id = o.id)
        """
    )
    if not table_exists(cr, "stock_picking"):
        return
    cr.execute(
        """
        UPDATE fsm_order o
           SET pan_delivery_ids = found.ids
          FROM (SELECT f.id, jsonb_agg(p.id ORDER BY p.id) AS ids
                  FROM fsm_order f
                  JOIN fsm_location l ON l.id = f.location_id
                  JOIN stock_picking p ON p.origin = f.name
                                      AND p.company_id = f.company_id
                                      AND p.partner_id = l.partner_id
                 WHERE EXISTS (SELECT 1 FROM pan_fsm_material m
                                WHERE m.order_id = f.id)
                 GROUP BY f.id) found
         WHERE o.id = found.id AND o.pan_delivery_ids IS NULL
        """
    )
