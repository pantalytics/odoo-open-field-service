from . import models


def post_init_hook(env):
    env["fsm.order"]._pan_sync_helpdesk_action()
