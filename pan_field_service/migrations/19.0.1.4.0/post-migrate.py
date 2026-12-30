# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["fsm.stage"]._pan_share_stages()
    # Hours from a migrated task are not in Time worked, Stop's are.
    cr.execute(
        """
        UPDATE account_analytic_line l SET pan_from_clock = true
          FROM fsm_order o
         WHERE l.pan_fsm_order_id = o.id
           AND o.pan_source_model IS DISTINCT FROM 'project.task'
        """
    )
