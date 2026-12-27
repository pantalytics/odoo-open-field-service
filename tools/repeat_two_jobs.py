"""Two at the same moment, each in a transaction of their own, on one series of visits.
For `odoo shell` on a throwaway database with pan_field_service: it commits.
Part of tools/ci_test.sh, mode worksheets."""

import logging
import threading
import time
from datetime import timedelta

from odoo import Command, api, fields
from odoo.modules.registry import Registry
from odoo.service.model import retrying

group = env.ref("fieldservice.group_fsm_dispatcher")
planner = env["res.users"].create(
    {
        "name": "ci_planner",
        "login": "ci_planner",
        "tz": "Europe/Amsterdam",
        "group_ids": [Command.link(group.id)],
    }
)
customer = env["res.partner"].create({"name": "CI repeat"})
site = env["fsm.location"].create({"name": "CI repeat", "owner_id": customer.id})
company = env.company
start = fields.Datetime.now().replace(microsecond=0) + timedelta(days=1)
RULE = {
    "pan_repeat_interval": 1,
    "pan_repeat_unit": "week",
    "pan_repeat_type": "forever",
}


def new_order(**values):
    company.pan_repeat_ahead = 1
    order = env["fsm.order"].with_user(planner)
    vals = {"location_id": site.id, "scheduled_date_start": start, "pan_title": "One"}
    order = order.create({**vals, **values})
    company.pan_repeat_ahead = 6  # so the job has something to make
    env.cr.commit()
    return order


def both(*jobs):
    """Both have read before one of them writes."""
    ready, done = threading.Barrier(len(jobs)), [None] * len(jobs)

    def work(i, uid, job, retry):
        with Registry(env.cr.dbname).cursor() as cr:
            theirs, tries = api.Environment(cr, uid, {}), []

            def once():
                tries.append(1)
                cr.execute("SELECT count(*) FROM fsm_order")  # the snapshot
                if len(tries) == 1:
                    ready.wait(20)
                job(theirs)
                theirs.flush_all()
                time.sleep(0.3)

            retrying(once, theirs) if retry else once()
            cr.commit()
            done[i] = len(tries)

    threads = [threading.Thread(target=work, args=(i, *j)) for i, j in enumerate(jobs)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(120)
    env.cr.rollback()
    env.invalidate_all()
    assert None not in done, done
    return done


def days(series):
    found = env["fsm.order"].search([("pan_repeat_id", "=", series.id)])
    found = sorted(found.mapped("pan_repeat_date"))
    assert len(found) == len(set(found)), found
    gaps = {(b - a).days for a, b in zip(found, found[1:], strict=False)}
    assert gaps == {7}, found
    return found


def job(theirs):
    theirs["pan.fsm.repeat"]._cron_make_visits()


def change(order, **values):
    return lambda theirs: theirs["fsm.order"].browse(order.id).write(values)


root = env.ref("base.user_root").id
logging.getLogger("odoo.sql_db").setLevel(logging.CRITICAL)  # two of one day: refused

for turn in range(3):
    order = new_order(**RULE, pan_recurring=True)
    few = len(days(order.pan_repeat_id))
    both((root, job, False), (root, job, False))
    many = days(order.pan_repeat_id)
    assert len(many) > few + 15 and order.pan_repeat_id.made == len(many), many
    assert not order.pan_repeat_id.problem, order.pan_repeat_id.problem
    print("two jobs:", few, "->", len(many))

for turn in range(3):
    order = new_order(**RULE, pan_recurring=True)
    later = change(order, pan_title="Two", pan_repeat_update="later")
    tries = both((root, job, False), (planner.id, later, True))
    job(env)
    days(order.pan_repeat_id)
    visits = env["fsm.order"].search([("pan_repeat_id", "=", order.pan_repeat_id.id)])
    assert set(visits.mapped("pan_title")) == {"Two"}, visits.mapped("pan_title")
    print("the job, and a planner who changes them all:", tries, len(visits))

order = new_order()
number = env["pan.fsm.repeat"].with_context(active_test=False).search_count([])
switch = change(order, pan_recurring=True, **RULE)
tries = both((planner.id, switch, True), (planner.id, switch, True))
days(order.pan_repeat_id)
found = env["pan.fsm.repeat"].with_context(active_test=False).search_count([])
assert found == number + 1, (number, found)
print("switched on twice:", tries)

order = new_order(**RULE, pan_recurring=True)
tries = both((root, job, False), (planner.id, change(order, pan_recurring=False), True))
assert not order.pan_repeat_id.active
number = len(days(order.pan_repeat_id))
job(env)
assert len(days(order.pan_repeat_id)) == number
print("the job, and somebody who stops it:", tries, number)
print("CI two jobs: ok")
