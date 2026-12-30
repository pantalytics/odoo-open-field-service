# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

KEY = "pan_material_import"


class _Import:
    """An object of ours: a context that comes in over RPC cannot hold it, so nobody
    switches a check off from outside, also not where we work as superuser."""

    def __repr__(self):
        return "IMPORT"


# with_context(pan_material_import=IMPORT), as superuser. See Materials in README.md.
IMPORT = _Import()


def is_import(env):
    """Worksheets from another system come in with their own answers and moments, also on
    an order that is signed, and leave no notes of today."""
    return env.su and env.context.get(KEY) is IMPORT
