# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).


def migrate(cr, version):
    """Who is working during the update goes on working."""
    cr.execute(
        """
        INSERT INTO pan_fsm_clock (order_id, user_id, started_at, create_uid,
                                   write_uid, create_date, write_date)
        SELECT id, pan_started_by_id, pan_started_at, pan_started_by_id,
               pan_started_by_id, now() AT TIME ZONE 'UTC', now() AT TIME ZONE 'UTC'
          FROM fsm_order
         WHERE pan_timer_running
           AND pan_started_by_id IS NOT NULL
           AND pan_started_at IS NOT NULL
        ON CONFLICT DO NOTHING
        """
    )
