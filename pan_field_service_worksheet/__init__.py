from . import models
from . import wizard


def uninstall_hook(env):
    """Odoo drops the tables and leaves the files of their records behind. The reports
    that were sent stay on the orders."""
    env["ir.attachment"].search(
        [
            ("res_model", "=like", "pan.fsm.worksheet%"),
            ("id", "!=", False),  # also the files of fields
        ]
    ).unlink()
