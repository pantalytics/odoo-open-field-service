# pan_field_service

Field Service for Odoo 19 Community, the module `pan_field_service` ("Field
Service Pro"), on top of OCA's `fieldservice` and `fieldservice_account`
(`OCA/field-service`, branch 19.0). One of the gap apps (odoo-mcp-pro-admin
`docs/plans/gap-apps.md`): depend on the OCA, never copy it; never copy
Odoo Enterprise (OEEL-1). Future public repository:
`pantalytics/odoo-open-field-service`.

## Checks

```bash
tools/ci_test.sh                         # Docker: official odoo:19.0 image, two databases
OCA_FIELD_SERVICE=/path/to/oca/field-service OCA_HELPDESK=/path/to/oca/helpdesk \
  ODOO_SRC=/path/to/odoo ODOO_PYTHON=/path/to/python tools/ci_test.sh   # no Docker
BASE_REF=origin/main tools/ci_version_bump.sh
ruff check . && ruff format --check .
```

The mode `timeline` needs `OPEN_PLANNING=/path/to/odoo-open-planning`, the mode `appointment`
`OPEN_APPOINTMENTS=/path/to/odoo-open-appointments`, or it says it was not run.

`tools/ci_test.sh` installs twice: `alone` (the module and its
dependencies, plus OCA fieldservice's own tests) and `with` (plus
`hr_timesheet`, `sale_timesheet`, `sale_stock` and OCA `helpdesk_mgmt`,
`helpdesk_mgmt_fieldservice`, `fieldservice_project`, `fieldservice_sale`). Tests that depend on an optional
module branch on whether it is there and log
`pan_field_service branch: <name> on|off`; the script fails when a branch
did not run in the database that should have run it.

## Rules

- Fields we add to OCA or Odoo models carry the `pan_` prefix. Reuse OCA's
  fields where they exist: `signature`, `signed_by`, `signed_on` for the
  sign-off, `resolution` for the work notes, `date_start` / `date_end` for
  the actual start and end, `invoice_lines` for the invoice link.
- What a ticket and an order show of each other is `pan_field_service_helpdesk`,
  an `auto_install` module that depends on both.
- Worksheets are `pan_field_service_worksheet`, `auto_install`; its decisions are in
  `docs/WORKSHEETS.md`. It uses hooks of `pan_field_service` (`_pan_signed_fields`,
  `_pan_signed_models`, `_pan_resent_fields`, `_pan_check_filled_in`, and
  `PAN_BEFORE_BUTTON` on the bus of the phone form) that do nothing alone.
- All technicians next to each other is `pan_field_service_timeline`, `auto_install` with the
  Gantt view of `odoo-open-planning`; nothing here needs it. A drag comes in at `pan_gantt_write`
  and goes through the normal `write`; `pan_worker_ids` is `person_id` and `person_ids` in one.
- A work order from an online appointment is `pan_field_service_appointment`, `auto_install` with
  `pan_appointments`. The booking tells the customer, also when the order is moved: an order with a
  live booking (`_pan_live_booking`) mails nothing itself. What superuser writes on an order does not go to the booking.
- `pan_field_service_offline` does what a phone did without a connection through the normal
  buttons. Code that says when a button was pressed uses `_pan_moment()`, not `now()`. What a
  signature covers is also in `_pan_offline_parts`.
- Timesheets, the helpdesk and stock are seams, never dependencies: check the
  model or field (`env.get(...)`, `"project_id" in ..._fields`).
- Time worked (`pan_duration`) and the timesheet lines of the clock
  (`pan_from_clock`) are the same hours. Code that writes `pan_duration`
  itself does so as superuser with `pan_clock=True` in the context; without it the write is an
  office correction and changes the timesheet line too.
- A running clock is a `pan.fsm.clock`, one per user. `pan_timer_running`,
  `pan_started_at` and `pan_started_by_id` on the order follow it.
- What a signature covers is `SIGNED` in `fsm_order_signed.py`. A model that
  hangs on an order, its files too (`ir_attachment.py`), calls `_pan_check_not_signed_off()` before and after its write.
- A visit that comes back is a `pan.fsm.repeat`; its orders carry `pan_repeat_id`.
- A screen somebody types in while it opens has a model with `withCache = false`: Odoo shows what the
  browser kept first, and what is typed in that moment is lost.
- What outlives a component, like the keeper of the worksheet answers, takes its services from the
  model of the form: Odoo never answers what a destroyed component asked, and Finish waited for it.
- A line somebody adds on the phone inherits `pan.fsm.resend` and has `pan_key` in its view, or
  a save sent twice makes it twice. A button pressed too late answers with `_pan_say()`, not
  with an error: after an error the screen stays as it was.
- How many materials left the stock is never stored: `_pan_stock_moves()` reads
  the deliveries of the order.
- What people do and whether it was run is in `docs/SCENARIOS.md`; the browser
  ones are `tools/e2e/run.sh`. A scenario nobody ran is `✗`.
- Bump `version` in the module's `__manifest__.py` on every change to it.
- Tests that depend on time freeze both clocks (`FieldServiceCase.at`):
  freezegun for Python, `cr._now` for the database.
- Every new text gets its Dutch in `i18n/nl.po` (`tests/test_dutch.py` stops
  without), one in OCA's screens in `i18n_extra/nl.po`. Make the `.pot` from a fresh
  database, not from one the tests or a person changed. What a customer or a
  technician reads goes through `models/languages.py`.
- English for code, commits and docs. No em-dashes in user-facing text.
  Public repository: no customer names.

## Odoo Enterprise's code

Odoo Enterprise's code is confidential: never open, search, copy, quote or
summarize it, even if you can reach it. That covers `odoo/enterprise`, `+e`
source archives, the files of an Enterprise database or container, and pieces
of it in a chat, issue or search result. The same goes for another vendor's
app for the same job.

Work from Odoo's public documentation (note the page and the date in
`docs/PARITY.md`), Community's code, OCA code within its licence and with
credit, and what users say they need. Names and types of fields in a database
that is migrated are for the migration only.

If you did see some of it: stop, change nothing in this repository, and report
what you saw. Never remove a `Claude-Session` line from a commit.
