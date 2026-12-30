"""Takes pan_field_service_timeline away with planned orders in the database, brings it back, and
then takes pan_web_gantt away, which takes it along: the screens of Field Service open after each and the
orders stay as they were. Part of tools/ci_test.sh, mode timeline."""

from datetime import datetime, timedelta

NAME = "pan_field_service_timeline"
ACTIONS = [
    "fieldservice.action_fsm_operation_order",
    "fieldservice.action_fsm_dash_order",
    "pan_field_service.action_my_work_window",
]
WHAT = ["name", "person_id", "person_ids", "scheduled_date_start", "scheduled_date_end"]


def modes():
    return {
        xmlid: [mode for __, mode in env.ref(xmlid)._get_action_dict()["views"]]
        for xmlid in ACTIONS
    }


def check(there):
    """Every screen opens, and has the timeline or not."""
    env.transaction.reset()
    for xmlid, found in modes().items():
        assert ("pan_gantt" in found) == there, (xmlid, found)
        assert len(found) > 1, (xmlid, found)
        action = env.ref(xmlid)
        env["fsm.order"].get_views(action._get_action_dict()["views"])
    assert ("pan_worker_ids" in env["fsm.order"]._fields) == there
    assert env["fsm.order"].browse(orders.ids).read(WHAT) == before


def button(name, what):
    module = env["ir.module.module"].search([("name", "=", name)])
    getattr(module, f"button_immediate_{what}")()
    env.transaction.reset()


def left():
    env.cr.execute("SELECT count(*) FROM ir_model_data WHERE module = %s", [NAME])
    return env.cr.fetchone()[0]


owner = env["res.partner"].create({"name": "Uninstall", "city": "Utrecht"})
location = env["fsm.location"].create({"partner_id": owner.id, "owner_id": owner.id})
ann, bob = env["fsm.person"].create([{"name": "Ann"}, {"name": "Bob"}])
start = datetime.now().replace(hour=8, minute=0, second=0, microsecond=0)
orders = env["fsm.order"].create(
    [
        {
            "location_id": location.id,
            "pan_worker_ids": [(6, 0, (ann | bob).ids)],
            "scheduled_date_start": start + timedelta(days=day),
            "scheduled_duration": 2,
        }
        for day in range(3)
    ]
)
env.cr.commit()
before = orders.read(WHAT)
assert before[0]["person_id"] and before[0]["person_ids"]

check(True)
button(NAME, "uninstall")
check(False)
assert not left()
button(NAME, "install")
check(True)
button("pan_web_gantt", "uninstall")
check(False)
assert not left()
print(f"CI timeline uninstall: ok, {len(orders)} orders")
