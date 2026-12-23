# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.tools.sql import table_exists


def migrate(cr, version):
    """Nobody works on an order whose clock went with its user. The
    deliveries of 19.0.1.6.0 are found by the number of their order."""
    cr.execute(
        """
        UPDATE fsm_order o
           SET pan_timer_running = false, pan_started_by_id = NULL
         WHERE pan_timer_running
           AND NOT EXISTS (SELECT 1 FROM pan_fsm_clock c WHERE c.order_id = o.id)
        """
    )
    # The reports that Finish sent before the order kept which ones they are.
    cr.execute(
        """
        INSERT INTO pan_fsm_order_report_rel (order_id, attachment_id)
        SELECT DISTINCT o.id, a.id
          FROM fsm_order o
          JOIN mail_message m ON m.model = 'fsm.order' AND m.res_id = o.id
                             AND m.message_type = 'comment'
          JOIN message_attachment_rel r ON r.message_id = m.id
          JOIN ir_attachment a ON a.id = r.attachment_id
         WHERE a.res_model = 'fsm.order' AND a.res_id = o.id
           AND a.mimetype = 'application/pdf'
           AND strpos(a.name, o.name) > 0
            ON CONFLICT DO NOTHING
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
