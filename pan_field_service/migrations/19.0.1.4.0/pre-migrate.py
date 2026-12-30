# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).


def migrate(cr, version):
    """One clock per person is an index now. Of two that run, the earlier one
    ended when the later one was started."""
    cr.execute(
        """
        UPDATE fsm_order o
           SET pan_timer_running = false,
               pan_stopped_at = later.at,
               pan_duration = coalesce(o.pan_duration, 0)
                   + extract(epoch FROM later.at - o.pan_started_at) / 3600,
               pan_started_by_id = NULL
          FROM (SELECT id, lead(pan_started_at) OVER (
                           PARTITION BY pan_started_by_id
                           ORDER BY pan_started_at, id) AS at
                  FROM fsm_order
                 WHERE pan_timer_running AND pan_started_by_id IS NOT NULL) later
         WHERE later.id = o.id AND later.at IS NOT NULL
     RETURNING o.id
        """
    )
    closed = [str(order_id) for (order_id,) in cr.fetchall()]
    if closed:  # 19.0.1.5.0 leaves a note on them
        cr.execute(
            "INSERT INTO ir_config_parameter (key, value) "
            "VALUES ('pan_field_service.closed_clocks', %s) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            [",".join(closed)],
        )
