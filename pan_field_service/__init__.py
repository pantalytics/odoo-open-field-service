from . import controllers
from . import models
from . import wizard
from .hooks import pre_init_hook, speak_own_language


def post_init_hook(env):
    env["fsm.stage"]._pan_setup()
    env["fsm.order"]._pan_sync_helpdesk_action()
    env["fsm.order"]._pan_sync_sale_action()
    env["res.company"].with_context(active_test=False).search([])._pan_tax_labour()
    speak_own_language(env)


def uninstall_hook(env):
    """Orders in the two stages that go with this module are open work: they
    go back to New instead of having no stage."""
    env["ir.actions.act_window"]._pan_take_map_away()
    ours = env["fsm.stage"]
    for name in ("fsm_stage_scheduled", "fsm_stage_in_progress"):  # may be deleted
        ours |= env.ref(f"pan_field_service.{name}", raise_if_not_found=False) or ours
    left = env["fsm.order"].search([("stage_id", "in", ours.ids)])
    if left:
        others = [
            ("stage_type", "=", "order"),
            ("is_closed", "=", False),
            ("id", "not in", ours.ids),
        ]
        new = env.ref("fieldservice.fsm_stage_new", raise_if_not_found=False)
        new = new or env["fsm.stage"].search(others, order="sequence", limit=1)
        if new:
            left.write({"stage_id": new.id})
