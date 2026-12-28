"""After the update: it did not stop, and of the setup nothing came back. Then the module
goes. Part of tools/ci_test.sh, mode update."""

module = env["ir.module.module"].search([("name", "=", "pan_field_service")])
assert (
    module.state == "installed" and module.latest_version == module.installed_version
), module.latest_version
for name in env["ir.config_parameter"].get_param("ci.deleted").split(","):
    assert not env.ref(name, raise_if_not_found=False), f"{name} came back"
for name in env["ir.config_parameter"].get_param("ci.back").split(","):
    assert env.ref(name, raise_if_not_found=False), f"{name} is still away"
assert not env["mail.mail"].search([("model", "=like", "fsm.%")])
module.button_immediate_uninstall()
print("CI after: ok")
