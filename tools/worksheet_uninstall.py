"""Uninstalls pan_field_service_worksheet with filled in and signed worksheets on work
orders: the orders stay as they were, nothing of the worksheets is left behind. After
worksheet_two_people.py, which made them. Part of tools/ci_test.sh, mode worksheets."""

FILES = [("res_model", "=like", "pan.fsm.worksheet%"), ("id", "!=", False)]
WHAT = ["name", "signed_by", "signed_on", "stage_id", "person_id"]

orders = env["fsm.order"].search([("pan_worksheet_ids", "!=", False)])
signed = orders.filtered("signature")
signed[0].with_user(signed[0].person_id.partner_id.user_ids[0]).pan_action_finish()
env.cr.commit()
assert signed and signed[0].is_closed and signed[0].message_attachment_count
before = orders.read(WHAT)
signatures = signed.mapped("signature")
files = env["ir.attachment"].sudo().search(FILES)
assert len(files) >= 2 * len(orders)

module = env["ir.module.module"].search([("name", "=", "pan_field_service_worksheet")])
module.button_immediate_uninstall()

env.transaction.reset()
orders = env["fsm.order"].browse(orders.ids)
assert "pan_worksheet_ids" not in orders._fields
assert orders.read(WHAT) == before
assert orders.browse(signed.ids).mapped("signature") == signatures
assert orders.browse(signed.ids)[0].message_attachment_count, "the report that was sent"
assert not env["ir.attachment"].sudo().search(FILES)
env.cr.execute("SELECT tablename FROM pg_tables WHERE tablename LIKE '%worksheet%'")
assert not env.cr.fetchall()
env.cr.execute(
    "SELECT name FROM ir_model_data WHERE module = 'pan_field_service_worksheet'"
)
assert not env.cr.fetchall()
env["fsm.order"].get_view(env.ref("pan_field_service.fsm_order_form_mobile").id)
copied = orders[0].copy()
copied.write({"signature": signatures[0], "signed_by": "Ada"})
print(f"CI uninstall: ok, {len(orders)} orders, {len(files)} files")
