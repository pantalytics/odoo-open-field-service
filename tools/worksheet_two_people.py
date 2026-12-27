"""Two people at the same moment, each in a transaction of their own, on one worksheet.
For `odoo shell` on a throwaway database with pan_field_service_worksheet: it commits.
Part of tools/ci_test.sh, mode worksheets."""

import threading
import time

from odoo import Command, api
from odoo.exceptions import UserError
from odoo.modules.registry import Registry
from odoo.service.model import retrying

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAFElEQVR4nGPUiDrBgA0wYRUdtBIABbMBWhzDM6AAAAAASUVORK5CYII="
group = env.ref("pan_field_service.group_technician")
users = env["res.users"].create(
    [
        {"name": n, "login": n, "tz": "UTC", "group_ids": [Command.link(group.id)]}
        for n in ("ci_one", "ci_two")
    ]
)
workers = env["fsm.person"].create([{"partner_id": u.partner_id.id} for u in users])
customer = env["res.partner"].create({"name": "CI customer"})
location = env["fsm.location"].create({"name": "CI", "owner_id": customer.id})
template = env["pan.fsm.worksheet.template"].create(
    {
        "name": "CI",
        "question_ids": [
            Command.create({"name": "First", "question_type": "text"}),
            Command.create({"name": "Second", "question_type": "text"}),
            Command.create({"name": "Photo", "question_type": "photo"}),
        ],
    }
)


def new_order():
    order = env["fsm.order"].create(
        {
            "location_id": location.id,
            "person_id": workers[0].id,
            "person_ids": [Command.set(workers.ids)],
        }
    )
    env["pan.fsm.worksheet"].create(
        {"order_id": order.id, "template_id": template.id}
    ).answer_ids[2].photo = PNG
    env.cr.commit()
    return order


def together(*jobs):
    """As two requests: read, wait for the other to have read as well, then write."""
    both, said = threading.Barrier(len(jobs)), [None] * len(jobs)

    def work(i, user, job):
        with Registry(env.cr.dbname).cursor() as cr:
            theirs = api.Environment(cr, user.id, {})
            tries = []

            def once():
                tries.append(1)
                cr.execute("SELECT count(*) FROM fsm_order")  # the snapshot
                if len(tries) == 1:
                    both.wait(20)
                job(theirs)
                time.sleep(0.5)

            try:
                retrying(once, theirs)
                said[i] = len(tries)
            except UserError as error:
                cr.rollback()
                said[i] = str(error)

    threads = [threading.Thread(target=work, args=(i, *j)) for i, j in enumerate(jobs)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert None not in said, said
    env.invalidate_all()
    env.cr.rollback()
    return said


def on_screen(order, answer, text):
    commands = [Command.update(answer.id, {"value_text": text, "version": 0})]
    return lambda theirs: (
        theirs["fsm.order"]
        .browse(order.id)
        .write({"pan_worksheet_answer_ids": commands})
    )


one, two = users
order = new_order()
first, second, _photo = order.pan_worksheet_answer_ids
tries = together(
    (one, on_screen(order, first, "of one")), (two, on_screen(order, second, "of two"))
)
assert (first.value_text, second.value_text) == ("of one", "of two"), tries
print("two questions:", tries)

# The same question: one of the two is there, and the other was not written over it.
order = new_order()
first = order.pan_worksheet_answer_ids[0]
tries = together(
    (one, on_screen(order, first, "of one")), (two, on_screen(order, first, "of two"))
)
assert first.version == 1 and first.value_text.startswith("of "), first.version
assert first.filled_by_id == (one if first.value_text == "of one" else two)
print("the same question:", tries, first.value_text)

# One lets the customer sign, and at that moment the other saves an answer or adds a
# worksheet. Or the other is first, and it is there when they sign, or it is refused.
for turn in range(8):
    order = new_order()
    first, _second, _photo = order.pan_worksheet_answer_ids
    adds, signs_first = turn % 2, turn % 4 > 1

    def sign(theirs, order=order, wait=not signs_first):
        time.sleep(0.3 if wait else 0)
        theirs["fsm.order"].browse(order.id).write({"signature": PNG, "signed_by": "A"})
        theirs.flush_all()

    def other(theirs, order=order, answer=first, adds=adds, wait=signs_first):
        time.sleep(0.3 if wait else 0)
        if adds:
            theirs["pan.fsm.worksheet"].create(
                {"order_id": order.id, "template_id": template.id}
            )
        else:
            theirs[answer._name].browse(answer.id).write({"value_text": "late"})

    said = together((one, sign), (two, other))
    refused = isinstance(said[1], str) and "The customer signed" in said[1]
    there = len(order.pan_worksheet_ids) == 2 if adds else first.value_text == "late"
    assert order.signature and refused == signs_first and there != refused, said
    print("adds" if adds else "saves", "and signs:", said)

# The dialog to add a worksheet, sent twice at once.
order = new_order()
Add = env["pan.fsm.worksheet.add"].with_user(one)
asked = Add.create({"order_id": order.id, "template_id": template.id})
env.cr.commit()


def add(theirs):
    theirs[asked._name].browse(asked.id).action_add()


try:
    print("add twice:", together((one, add), (one, add)))
except Exception as error:
    print("add twice:", error)
assert len(order.pan_worksheet_ids) == 2, order.pan_worksheet_ids
print("CI two people: ok")
