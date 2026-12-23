# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).


def migrate(cr, version):
    """One clock per user moved to its own table (pan.fsm.clock)."""
    cr.execute("DROP INDEX IF EXISTS fsm_order_pan_one_clock_per_user")
