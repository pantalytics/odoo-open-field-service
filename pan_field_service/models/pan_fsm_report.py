# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.tools import SQL

# Traffic, and somebody who greets the customer first.
LATE_AFTER = "15 minutes"


class PanFsmReport(models.Model):
    """The work orders in numbers, one row each, for the manager.

    A query and not a table: nothing to keep up to date and nothing to fill on
    an update. What is billed and what is left follows the rules of Create
    invoice (fsm_order_invoice.py, pan_fsm_material.py); test_report.py holds
    the two next to each other."""

    _name = "pan.fsm.report"
    _description = "Work Orders Analysis"
    _auto = False
    _rec_name = "order_id"
    _order = "date desc, id desc"
    _depends = {
        "fsm.order": [
            "company_id",
            "date_end",
            "date_start",
            "location_id",
            "pan_duration",
            "person_id",
            "scheduled_date_start",
            "scheduled_duration",
            "stage_id",
            "team_id",
            "type",
        ],
        "fsm.stage": ["is_closed", "is_invoiceable"],
        "fsm.location": ["owner_id"],
        "pan.fsm.material": ["discount", "order_id", "price_unit", "quantity"],
        "account.move": ["move_type", "reversed_entry_id", "state"],
        "account.move.line": [
            "balance",
            "discount",
            "fsm_order_ids",
            "pan_fsm_material_id",
            "price_unit",
            "product_uom_id",
            "quantity",
        ],
        "account.analytic.line": ["pan_from_clock", "pan_fsm_order_id", "unit_amount"],
    }

    order_id = fields.Many2one("fsm.order", string="Work Order", readonly=True)
    date = fields.Datetime("Planned Date", readonly=True)
    date_done = fields.Datetime("End Date", readonly=True)
    company_id = fields.Many2one("res.company", readonly=True)
    currency_id = fields.Many2one("res.currency", readonly=True)
    person_id = fields.Many2one("fsm.person", string="Worker", readonly=True)
    team_id = fields.Many2one("fsm.team", readonly=True)
    type_id = fields.Many2one("fsm.order.type", readonly=True)
    customer_id = fields.Many2one("res.partner", string="Customer", readonly=True)
    location_id = fields.Many2one("fsm.location", readonly=True)
    stage_id = fields.Many2one("fsm.stage", readonly=True)
    is_closed = fields.Boolean("Closed", readonly=True)
    punctuality = fields.Selection(
        [("on_time", "On Time"), ("late", "Late")], readonly=True
    )
    hours_planned = fields.Float("Planned Hours", readonly=True)
    hours_worked = fields.Float("Hours Worked", readonly=True)
    hours_over = fields.Float("Worked More Than Planned", readonly=True)
    hours_invoiced = fields.Float("Hours Invoiced", readonly=True)
    hours_to_invoice = fields.Float("Hours to Invoice", readonly=True)
    material_invoiced = fields.Monetary("Materials Invoiced", readonly=True)
    material_to_invoice = fields.Monetary("Materials to Invoice", readonly=True)

    def pan_action_open_order(self):
        self.ensure_one()
        return self.order_id.get_formview_action()

    @api.model
    def _search(self, *args, **kwargs):
        """Lists and totals both begin here. PostgreSQL would compile the query
        first, which took 2.6 of the 3.4 seconds with 20,000 orders."""
        self.env.cr.execute("SET LOCAL jit = off")
        return super()._search(*args, **kwargs)

    @property
    def _table_query(self):
        digits = self.env["decimal.precision"].precision_get("Product Unit")
        hour = self.env.ref("uom.product_uom_hour")
        return SQL(
            QUERY,
            digits=digits,
            hour=hour.id,
            late=LATE_AFTER,
            fixed=self._sold_as_a_whole(),
            on_sale=self._hours_on_a_sales_order(),
            from_sale=self._line_of_a_sales_order(),
            cancelled=self.env["ir.model.data"]._xmlid_to_res_id(
                "fieldservice.fsm_stage_cancelled"
            )
            or 0,
        )

    # Without these apps their tables are not there

    def _line_of_a_sales_order(self):
        if "sale_line_ids" not in self.env["account.move.line"]._fields:
            return SQL("FALSE")
        return SQL(
            """EXISTS (SELECT 1 FROM sale_order_line_invoice_rel sold
                        WHERE sold.invoice_line_id = line.id)"""
        )

    def _sold_as_a_whole(self):
        """See fsm.order._pan_sold."""
        if "sale_line_id" not in self.env["fsm.order"]._fields:
            return SQL("FALSE")
        return SQL(
            """EXISTS (
                SELECT 1
                  FROM sale_order_line sold
                  JOIN sale_order sale ON sale.id = sold.order_id
             LEFT JOIN product_product product ON product.id = sold.product_id
             LEFT JOIN product_template template
                    ON template.id = product.product_tmpl_id
                 WHERE sale.state <> 'cancel'
                   AND (sold.id = o.sale_line_id
                        OR (o.sale_line_id IS NULL AND sold.order_id = o.sale_id
                            AND template.field_service_tracking = 'sale')))"""
        )

    def _hours_on_a_sales_order(self):
        """See account.analytic.line._pan_on_sales_order."""
        line = self.env["account.analytic.line"]._fields
        if "so_line" not in line:
            return SQL("SELECT NULL::integer AS order_id, 0 AS hours WHERE FALSE")
        billed = SQL("FALSE")
        if "timesheet_invoice_id" in line:
            billed = SQL(
                """EXISTS (SELECT 1 FROM account_move invoice
                            WHERE invoice.id = time.timesheet_invoice_id
                              AND (invoice.state <> 'cancel'
                                   OR invoice.payment_state = 'invoicing_legacy'))"""
            )
        return SQL(
            """SELECT time.pan_fsm_order_id AS order_id, SUM(time.unit_amount) AS hours
                 FROM account_analytic_line time
            LEFT JOIN sale_order_line sold ON sold.id = time.so_line
            LEFT JOIN sale_order sale ON sale.id = sold.order_id
                WHERE time.pan_fsm_order_id IS NOT NULL AND time.pan_from_clock
                  AND (sale.state <> 'cancel' OR %s)
             GROUP BY time.pan_fsm_order_id""",
            billed,
        )


# line: what is on invoices, per order for the work and per material. In hours,
# or in the unit of the product; a price for the work as a whole has no count.
# invoice: per invoice, less its own credit notes. Those at a lower price than
# the invoice are a discount and give nothing back.
QUERY = """
WITH hour AS (
    SELECT factor, split_part(parent_path, '/', 1) AS root
      FROM uom_uom WHERE id = %(hour)s
), linked AS (
    SELECT rel.fsm_order_id AS order_id, NULL::integer AS material_id,
           line.id AS line_id, NULL::numeric AS unit
      FROM fsm_order_account_move_line_rel rel
      JOIN account_move_line line ON line.id = rel.account_move_line_id
     WHERE line.pan_fsm_material_id IS NULL
 UNION ALL
    SELECT material.order_id, material.id, line.id, unit.factor
      FROM account_move_line line
      JOIN pan_fsm_material material ON material.id = line.pan_fsm_material_id
      JOIN product_product product ON product.id = material.product_id
      JOIN product_template template ON template.id = product.product_tmpl_id
      JOIN uom_uom unit ON unit.id = template.uom_id
), counted AS (
    SELECT linked.order_id, linked.material_id, line.balance, line.quantity,
           move.move_type = 'out_refund' AS refund,
           CASE WHEN move.move_type = 'out_refund'
                THEN move.reversed_entry_id ELSE move.id END AS invoice_id,
           currency.decimal_places AS places,
           linked.material_id IS NOT NULL
               OR (NOT %(from_sale)s
                   AND (line.product_uom_id IS NULL
                        OR split_part(unit.parent_path, '/', 1) = hour.root))
               AS counts,
           line.quantity * CASE WHEN line.product_uom_id IS NULL THEN 1
                ELSE unit.factor / COALESCE(linked.unit, hour.factor) END AS count,
           line.price_unit * line.quantity
               * (1 - COALESCE(line.discount, 0) / 100) AS amount
      FROM linked
CROSS JOIN hour
      JOIN account_move_line line ON line.id = linked.line_id
      JOIN account_move move ON move.id = line.move_id
      JOIN res_currency currency ON currency.id = move.currency_id
 LEFT JOIN uom_uom unit ON unit.id = line.product_uom_id
     WHERE (move.move_type = 'out_invoice' AND move.state <> 'cancel')
        OR (move.move_type = 'out_refund' AND move.state = 'posted')
), billed AS (
    SELECT order_id, material_id, invoice_id, MAX(places) AS places,
           COALESCE(SUM(count) FILTER (WHERE counts), 0) AS count,
           COALESCE(MIN(COALESCE(amount / NULLIF(count, 0), 0))
                    FILTER (WHERE counts), 0) AS price,
           COALESCE(SUM(quantity) FILTER (WHERE NOT counts), 0) AS whole
      FROM counted WHERE NOT refund
  GROUP BY order_id, material_id, invoice_id
), invoice AS (
    SELECT billed.order_id, billed.material_id,
           GREATEST(billed.count - COALESCE(SUM(back.count) FILTER (
               WHERE back.counts
                 AND ROUND(COALESCE(back.amount / NULLIF(back.count, 0), 0)::numeric,
                           billed.places)
                  >= ROUND(billed.price::numeric, billed.places)), 0), 0) AS count,
           billed.whole > COALESCE(
               SUM(back.quantity) FILTER (WHERE NOT back.counts), 0) AS whole
      FROM billed
 LEFT JOIN counted back
        ON back.refund AND back.invoice_id = billed.invoice_id
       AND back.order_id = billed.order_id
       AND back.material_id IS NOT DISTINCT FROM billed.material_id
  GROUP BY billed.order_id, billed.material_id, billed.invoice_id,
           billed.count, billed.whole
), work AS (
    SELECT order_id, SUM(count) AS hours, BOOL_OR(whole) AS whole
      FROM invoice WHERE material_id IS NULL GROUP BY order_id
), used AS (
    SELECT material_id, SUM(count) AS count
      FROM invoice WHERE material_id IS NOT NULL GROUP BY material_id
), left_over AS (
    SELECT material.order_id,
           SUM(GREATEST(ROUND((material.quantity - COALESCE(used.count, 0))::numeric,
                              %(digits)s), 0)
               * COALESCE(material.price_unit, 0)
               * (1 - COALESCE(material.discount, 0) / 100)) AS amount
      FROM pan_fsm_material material
 LEFT JOIN used ON used.material_id = material.id
  GROUP BY material.order_id
), sold_material AS (
    SELECT order_id, -SUM(balance) AS amount
      FROM counted WHERE material_id IS NOT NULL GROUP BY order_id
), on_sale AS (%(on_sale)s)
SELECT o.id, o.id AS order_id, o.scheduled_date_start AS date, o.date_end AS date_done,
       o.company_id, company.currency_id, o.person_id, o.team_id, o.type AS type_id,
       location.owner_id AS customer_id, o.location_id, o.stage_id, stage.is_closed,
       CASE WHEN o.scheduled_date_start IS NULL OR o.stage_id = %(cancelled)s THEN NULL
            WHEN COALESCE(o.date_start, CASE WHEN NOT COALESCE(stage.is_closed, FALSE)
                     THEN NOW() AT TIME ZONE 'UTC' END)
                 > o.scheduled_date_start + %(late)s::interval THEN 'late'
            WHEN o.date_start IS NOT NULL THEN 'on_time' END AS punctuality,
       COALESCE(o.scheduled_duration, 0) AS hours_planned,
       COALESCE(o.pan_duration, 0) AS hours_worked,
       CASE WHEN stage.is_closed AND o.stage_id <> %(cancelled)s
            THEN COALESCE(o.pan_duration, 0) - COALESCE(o.scheduled_duration, 0)
            ELSE 0 END AS hours_over,
       COALESCE(work.hours, 0)::float AS hours_invoiced,
       CASE WHEN stage.is_invoiceable AND NOT COALESCE(work.whole, FALSE)
                 AND NOT %(fixed)s
            THEN GREATEST(ROUND(
                ROUND((COALESCE(o.pan_duration, 0) - COALESCE(on_sale.hours, 0))::numeric,
                      %(digits)s) - COALESCE(work.hours, 0)::numeric, %(digits)s), 0)
            ELSE 0 END::float AS hours_to_invoice,
       COALESCE(sold_material.amount, 0) AS material_invoiced,
       CASE WHEN stage.is_invoiceable THEN COALESCE(left_over.amount, 0)
            ELSE 0 END AS material_to_invoice
  FROM fsm_order o
  JOIN res_company company ON company.id = o.company_id
  LEFT JOIN fsm_stage stage ON stage.id = o.stage_id
  LEFT JOIN fsm_location location ON location.id = o.location_id
  LEFT JOIN work ON work.order_id = o.id
  LEFT JOIN left_over ON left_over.order_id = o.id
  LEFT JOIN sold_material ON sold_material.order_id = o.id
  LEFT JOIN on_sale ON on_sale.order_id = o.id
"""
