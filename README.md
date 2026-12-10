# Field Service Pro for Odoo Community

For a company that sends technicians to its customers, on Odoo 19
Community. The module `pan_field_service` builds on the OCA field service
(`OCA/field-service`, branch 19.0) and adds the part a technician holds in
their hand: today's work on a phone, start and stop, notes and photos, the
customer's signature, and the report in the customer's mailbox.

| On a phone (390 px) | |
|---|---|
| ![My work today](docs/screenshots/phone-my-work-today.png) | ![A work order](docs/screenshots/phone-work-order.png) |
| ![Photos](docs/screenshots/phone-work-order-photos.png) | ![The signature](docs/screenshots/phone-work-order-signature.png) |

![The same work order on a desktop](docs/screenshots/desktop-work-order.png)

![My work today on a desktop](docs/screenshots/desktop-my-work-today.png)

## What you get

From OCA, as is:

- Work orders with locations, workers, teams, territories, equipment,
  templates and a calendar (`fieldservice`)
- Order stages, a sign wizard and OCA's own order report
- Invoice lines linked to orders and an Invoices button on the order
  (`fieldservice_account`)

Added here:

- **A ready setup on install.** The stages New, Scheduled, In progress,
  Done and Cancelled (OCA's New, Completed and Cancelled, with Completed
  renamed to Done and marked invoiceable), the default team named Field
  Service, and a **Technician** group: a technician sees and changes only
  the orders they are on (as the assigned worker or one of the workers).
  A New order that gets a worker and a planned start moves to Scheduled.
- **My work today.** A menu (My Work, and Field Service, Operations) that
  opens the technician's own orders planned for today in their time zone,
  plus any order they are still working on. A card per order: time,
  customer, address, stage, and Working now while the clock runs.
- **The order on a phone.** Big Start, Stop and Finish buttons, the
  customer's phone as a tap-to-call link, the address with an Open the
  route link (a plain maps URL, no API key), the request, work notes,
  photos as a gallery, and the signature pad.
- **Start and Stop.** Start sets the actual start and moves the order to In
  progress; Stop records the end and adds the time to Time worked, so a
  break in between does not count. Only Start and Stop set the time: a
  technician cannot write hours onto an order, and an order closed any
  other way (OCA's Complete, Cancel, a drag on the kanban) stops a running
  clock first. With `hr_timesheet` installed, every
  Stop also writes a timesheet line for the technician's employee, on the
  order's project (OCA `fieldservice_project`) or a Field Service project
  made the first time it is needed. Without `hr_timesheet` nothing changes.
- **Finish.** Needs the customer's signature and name. Stops a running
  clock, closes the order (Done), renders the work order report (what was
  asked, what was done, the time, the photos, the signature) and posts it
  on the order to the customer's address, so the customer gets it by mail.
  A customer without an email address gets nothing, and the order says so.
- **Create invoice.** On a Done order, for the hours worked, with the
  product Field service work (set its price to your hourly rate). The
  invoice lines are linked through `fieldservice_account`, so the order's
  Invoices button and the invoice's Field Service button work as OCA built
  them.
- **A seam for a helpdesk.** When `helpdesk.ticket` exists (OCA
  `helpdesk_mgmt`, which Helpdesk Pro builds on), a ticket gets the action
  Create work order: an order at the customer's service location with the
  ticket's title and description. No dependency on a helpdesk. With OCA
  `helpdesk_mgmt_fieldservice` installed the order is also linked to the
  ticket through its `ticket_id`.

## Layout

| Path | What |
|---|---|
| `pan_field_service/models/fsm_order.py` | Customer, phone and route; Scheduled; My work today; Create invoice |
| `pan_field_service/models/fsm_order_timer.py` | Start, Stop, Time worked and the timesheet line |
| `pan_field_service/models/fsm_order_finish.py` | Finish and the report mail |
| `pan_field_service/models/fsm_order_helpdesk.py` | The helpdesk seam |
| `pan_field_service/models/pan_fsm_photo.py` | Photos |
| `pan_field_service/views/fsm_order_views.xml` | The phone kanban and form, the office form additions |
| `pan_field_service/report/work_order_report.xml` | The work order report |
| `pan_field_service/security/` | The Technician group and its rules |

## Checks

```bash
tools/ci_test.sh
OCA_FIELD_SERVICE=/path/to/field-service OCA_HELPDESK=/path/to/helpdesk \
  ODOO_SRC=/path/to/odoo ODOO_PYTHON=/path/to/python tools/ci_test.sh
```

Two fresh databases: one with only this module and its dependencies (with
OCA fieldservice's own tests), one with `hr_timesheet` and OCA
`helpdesk_mgmt` added, so the timesheet line and the helpdesk action are
tested both ways.

## What the tests do not cover

- The PDF itself. In test mode Odoo renders reports as HTML (no
  wkhtmltopdf on the test image), so the tests check that Finish attaches
  the report and mails it, not how the PDF with photos and signature looks.
- The timesheet line on the order's own project with OCA
  `fieldservice_project`, and the `ticket_id` link with OCA
  `helpdesk_mgmt_fieldservice`. Neither module is installed in the CI
  databases; the tests cover the Field Service project and the plain
  helpdesk seam.

## Licence

LGPL-3.0 (see LICENSE). OCA's field service modules are AGPL-3.0 and are
used as dependencies, never copied. Nothing here is taken from Odoo
Enterprise.
