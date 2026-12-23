"""Run in odoo shell on a database with OCA fieldservice in use, before
pan_field_service comes in. Part of tools/ci_test.sh, mode update."""

for name, sequence in (("Planned", 30), ("Busy", 50)):
    env["fsm.stage"].create({"name": name, "sequence": sequence})
env["fsm.team"].create({"name": "Field Service"})
customer = env["res.partner"].create({"name": "Ada", "email": "ada@example.com"})
site = env["fsm.location"].create({"name": "Site", "owner_id": customer.id})
orders = env["fsm.order"].create([{"location_id": site.id} for _ in range(3)])
orders[0].action_complete()
env["mail.mail"].search([]).unlink()
env["ir.config_parameter"].set_param(
    "ci.last_message", env["mail.message"].search([], limit=1).id
)
env.cr.commit()
print("CI before: ok")
