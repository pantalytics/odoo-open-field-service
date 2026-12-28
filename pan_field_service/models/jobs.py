# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).


def setup_job(env, xmlid, values):
    """Once per installation, for a new database and for one in use: a job that somebody
    deleted does not come back."""
    params = env["ir.config_parameter"].sudo()
    # A model of ours has another id after the module was uninstalled and installed again.
    installation = str(env["ir.model"]._get("pan.fsm.repeat").id)
    if params.get_param(xmlid) == installation:
        return
    params.set_param(xmlid, installation)
    if env.ref(xmlid, raise_if_not_found=False):
        return
    job = (
        env["ir.cron"]
        .sudo()
        .create(
            {
                "state": "code",
                "interval_number": 1,
                "user_id": env.ref("base.user_root").id,
                **values,
            }
        )
    )
    env["ir.model.data"].sudo()._update_xmlids(
        [{"xml_id": xmlid, "record": job, "noupdate": True}]
    )
