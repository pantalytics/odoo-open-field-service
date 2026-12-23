# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import SUPERUSER_ID, Command, api


def migrate(cr, version):
    # At the end: Timesheets and Sales Timesheets may load after this module.
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["fsm.stage"]._pan_share_stages()
    _link_credit_notes(env)
    closed = _tell_about_closed_clocks(env)
    if "project_id" in env["account.analytic.line"]._fields:  # hr_timesheet
        _compare_with_timesheets(env, closed)


def _link_credit_notes(env):
    """A credit note was not linked to the work order of its invoice, nor was
    the invoice that replaced a credited one. Both count from now on."""
    env.cr.execute(
        """
        SELECT DISTINCT r.fsm_order_id, new.id
          FROM fsm_order_account_move_line_rel r
          JOIN fsm_order o ON o.id = r.fsm_order_id
          JOIN account_move_line old ON old.id = r.account_move_line_id
          JOIN account_move_line new
            ON new.product_id = old.product_id
           AND new.company_id = old.company_id
           AND new.display_type = 'product'
           AND new.move_id != old.move_id
          JOIN account_move m ON m.id = new.move_id
         WHERE (m.move_type = 'out_refund' AND m.reversed_entry_id = old.move_id
                AND (new.name = old.name OR NOT EXISTS (
                    SELECT 1 FROM fsm_order_account_move_line_rel other
                      JOIN account_move_line l ON l.id = other.account_move_line_id
                     WHERE l.move_id = old.move_id
                       AND other.fsm_order_id != r.fsm_order_id)))
            OR (m.move_type = 'out_invoice' AND m.invoice_origin = o.name
                AND new.name = old.name)
        """
    )
    moves = env["account.move"]
    for order_id, line_id in env.cr.fetchall():
        line = env["account.move.line"].browse(line_id)
        env["fsm.order"].browse(order_id).invoice_lines = [Command.link(line_id)]
        moves |= line.move_id
    moves._compute_fsm_order_ids()


def _tell_about_closed_clocks(env):
    """The update to 19.0.1.4.0 stopped a clock that somebody left running when
    they started the next order. Nobody pressed Stop, so there is no line."""
    params = env["ir.config_parameter"]
    ids = params.get_param("pan_field_service.closed_clocks") or ""
    orders = env["fsm.order"].browse(int(i) for i in ids.split(",") if i).exists()
    for order in orders:
        order.message_post(
            body=env._(
                "The clock on this order was still running when the next order was started. An update stopped it at that moment: Time worked is %(worked)s hours now, and the last stretch has no timesheet line. Check the hours before you invoice.",
                worked=f"{order.pan_duration:.2f}",
            ),
            subtype_xmlid="mail.mt_note",
        )
    params.search([("key", "=", "pan_field_service.closed_clocks")]).unlink()
    return orders


def _compare_with_timesheets(env, closed):
    """Time worked and the lines of Start and Stop are one number from now on.

    Where they differ, and Time worked is still what the only Start and Stop
    recorded, the line was corrected in Timesheets: Time worked follows. Of any
    other difference nobody can tell who is right (the office may have
    corrected the order, a clock may have been closed by an update): nothing
    changes and a note on the order says it.
    """
    env.cr.execute(
        """
        WITH clock AS (
            SELECT pan_fsm_order_id AS id, count(*) AS lines, sum(unit_amount) AS hours
              FROM account_analytic_line
             WHERE pan_from_clock AND pan_fsm_order_id IS NOT NULL
             GROUP BY pan_fsm_order_id)
        SELECT o.id, coalesce(o.pan_duration, 0), coalesce(clock.hours, 0),
               coalesce(clock.lines = 1 AND abs(
                   extract(epoch FROM o.pan_stopped_at - o.pan_started_at) / 3600
                   - o.pan_duration) < 0.001, false)
          FROM fsm_order o LEFT JOIN clock ON clock.id = o.id
         WHERE NOT coalesce(o.pan_timer_running, false)
           AND o.pan_stopped_at IS NOT NULL
           AND abs(coalesce(o.pan_duration, 0) - coalesce(clock.hours, 0)) > 0.01
           -- not the orders of before there were timesheets
           AND (clock.id IS NOT NULL OR o.pan_stopped_at >= (
                   SELECT min(create_date) FROM account_analytic_line
                    WHERE pan_from_clock))
         ORDER BY o.id
        """
    )
    for order_id, worked, logged, corrected in env.cr.fetchall():
        order = env["fsm.order"].browse(order_id)
        if order in closed:
            continue
        numbers = {"worked": f"{worked:.2f}", "logged": f"{logged:.2f}"}
        if corrected:
            order.with_context(pan_clock=True).pan_duration = logged
            body = env._(
                "Time worked was %(worked)s hours. It is %(logged)s now, as corrected in Timesheets.",
                **numbers,
            )
        else:
            body = env._(
                "Time worked is %(worked)s hours, but the timesheet lines of Start and Stop come to %(logged)s hours. Check which is right: Create invoice goes by Time worked.",
                **numbers,
            )
        billed = _billed_too_much(order, logged)
        if billed:
            body = f"{body} {billed}"
        order.message_post(body=body, subtype_xmlid="mail.mt_note")


def _billed_too_much(order, logged):
    """The invoices to look at when more is billed than was worked."""
    invoiced = order._pan_invoiced()[0]
    lines = order._pan_clock_lines(on_sales_order=True)
    sold = sum(lines.mapped("unit_amount"))
    right = min(order.pan_duration, logged)
    if not invoiced or invoiced + sold <= right + 0.01:
        return ""
    invoices = order.invoice_lines.move_id.filtered(
        lambda m: (
            m.move_type == "out_invoice"
            and m.state != "cancel"
            and m.payment_state != "reversed"
        )
    )
    return order.env._(
        "Billed already: %(invoiced)s hours on %(invoices)s and %(sold)s hours on a sales order. If %(right)s hours is right that is too much: credit the difference.",
        invoiced=f"{invoiced:.2f}",
        invoices=", ".join(invoices.mapped("display_name")),
        sold=f"{sold:.2f}",
        right=f"{right:.2f}",
    )
