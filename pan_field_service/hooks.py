# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from . import own_texts


def pre_init_hook(env):
    own_texts.keep(env)  # the stages and the team of OCA are there already


def speak_own_language(env):
    """Our stages are made after the Dutch came in."""
    module = env["ir.module.module"].search([("name", "=", "pan_field_service")])
    module._update_translations()
