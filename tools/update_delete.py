"""After the first install: nothing was sent about the old orders, also not by
a run of every cron. Then a manager deletes every record the setup made or
wrote on. Part of tools/ci_test.sh, mode update."""

for cron in env["ir.cron"].search([]):
    if cron.model_id.model != "publisher_warranty.contract":  # calls odoo.com
        cron.method_direct_trigger()
env.cr.commit()  # a job writes its progress in a transaction of its own
last = int(env["ir.config_parameter"].get_param("ci.last_message"))
new = env["mail.message"].search([("id", ">", last), ("model", "=like", "fsm.%")])
assert not new, new.mapped("body")
assert not env["mail.mail"].search([("model", "=like", "fsm.%")])
orders = env["fsm.order"].search([], order="id")
assert orders.mapped("stage_id.name") == ["Done", "New"], orders.mapped("stage_id.name")
assert not any(orders.mapped("pan_to_invoice"))

orders.stage_id = env["fsm.stage"].search([("name", "=", "Busy")])
orders.team_id = env["fsm.team"].search([("name", "=", "Field Service")])
data = env["ir.model.data"].search(
    [
        "|",
        "&",
        ("module", "=", "pan_field_service"),
        ("noupdate", "=", True),
        "&",
        ("module", "=", "fieldservice"),
        (
            "name",
            "in",
            (
                "fsm_stage_new",
                "fsm_stage_completed",
                "fsm_stage_cancelled",
                "fsm_team_default",
            ),
        ),
    ]
)
names = sorted(data.mapped("complete_name"))
assert len(names) >= 7, names
# What a company sets up, and a job it does not want, stay away. A mail template is what a
# button uses: like those of Odoo it comes back.
templates = [row.complete_name for row in data if row.model == "mail.template"]
rows = [(row.model, row.res_id) for row in data]
# A job before its server action, as the screen of the jobs does it.
for model, res_id in sorted(rows, key=lambda row: row[0] != "ir.cron"):
    # OCA's own could be deleted before this module was there.
    env[model].with_context(_force_unlink=True).browse(res_id).exists().unlink()
env["ir.config_parameter"].set_param("ci.back", ",".join(templates))
away = [name for name in names if name not in templates]
env["ir.config_parameter"].set_param("ci.deleted", ",".join(away))
# As from the version before: every migration script runs again.
env.cr.execute(
    "UPDATE ir_module_module SET latest_version = '19.0.1.0.0' WHERE name = 'pan_field_service'"
)
env.cr.commit()
print("CI delete: ok", names)
