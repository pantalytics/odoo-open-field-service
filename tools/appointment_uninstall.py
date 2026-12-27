"""Takes pan_field_service_appointment away with an appointment that has a work order in the
database, and brings it back: both stay as they were and their screens open. Part of
tools/ci_test.sh, mode appointment."""

from datetime import timedelta

NAME = "pan_field_service_appointment"
WHAT = ["name", "person_id", "scheduled_date_start", "description", "stage_id"]


def button(what):
    module = env["ir.module.module"].search([("name", "=", NAME)])
    getattr(module, f"button_immediate_{what}")()
    env.transaction.reset()


def check(there):
    env.transaction.reset()
    Booking, Order = env["pan.appointment.booking"], env["fsm.order"]
    assert ("work_order_id" in Booking._fields) == there
    assert ("pan_booking_ids" in Order._fields) == there
    for model in ("pan.appointment.booking", "pan.appointment.type", "fsm.order"):
        env[model].get_view(False, "form")
    assert Order.browse(order_id).read(WHAT) == before
    assert Booking.browse(booking_id).state == "booked"


me = env.ref("base.user_admin")
kind = env["pan.appointment.type"].create(
    {
        "name": "Uninstall",
        "create_work_order": True,
        "user_ids": [(6, 0, me.ids)],
        "slot_ids": [
            (0, 0, {"weekday": str(day), "start_hour": 0, "end_hour": 24})
            for day in range(1, 8)
        ],
    }
)
customer = env["res.partner"].create({"name": "Uninstall", "city": "Utrecht"})
booking = env["pan.appointment.booking"].create(
    {
        "type_id": kind.id,
        "partner_id": customer.id,
        "user_id": me.id,
        "start": env.cr.now().replace(tzinfo=None, minute=0, second=0, microsecond=0)
        + timedelta(days=3),
    }
)
env.cr.commit()
assert booking.state == "booked", booking.state
booking_id, order_id = booking.id, booking.work_order_id.id
assert order_id
before = booking.work_order_id.read(WHAT)

check(True)
button("uninstall")
check(False)
env.cr.execute("SELECT count(*) FROM ir_model_data WHERE module = %s", [NAME])
assert not env.cr.fetchone()[0]
button("install")
check(True)
print("CI appointment uninstall: ok")
