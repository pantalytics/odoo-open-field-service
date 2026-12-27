# Field Service Pro for Odoo Community

For a company that sends technicians to its customers, on Odoo 19
Community. The module `pan_field_service` builds on the OCA field service
(`OCA/field-service`, branch 19.0) and adds the part a technician holds in
their hand: today's work on a phone, start and stop, notes and photos, the
customer's signature, and the report in the customer's mailbox.

| On a phone (390 px) | |
|---|---|
| ![My work today](docs/screenshots/phone-my-work-today.png) | ![A work order](docs/screenshots/phone-work-order.png) |
| ![Materials and photos](docs/screenshots/phone-work-order-photos.png) | ![The signature](docs/screenshots/phone-work-order-signature.png) |

![The same work order on a desktop](docs/screenshots/desktop-work-order.png)

![My work today on a desktop](docs/screenshots/desktop-my-work-today.png)

![All technicians next to each other](docs/screenshots/desktop-timeline.png)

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
  The stages are for every company; a company without a team gets one with
  its first order. A company that had order stages of its own before goes on
  starting its orders in those, and its board shows a shared stage only when
  an order is in it. An order never starts in a closed stage: with New
  archived it starts in the first open stage.
- **A worker with a login.** The worker form (Master Data, Workers) has a
  User. It makes the user's own contact the worker, gives the Technician
  right when they have no field service right yet, and opens My work today
  when they sign in.
- **My work today.** What Field Service opens on for a technician. The office
  comes to its overview, and has it under Operations. It shows the technician's
  own orders planned for today in their time zone, plus any order they started
  and did not finish, and below those, under Not planned, the open work without
  a time. A card per order: time, customer, address, stage, and Working now
  while the clock runs. **All my work** next to it is every open order they are
  on, late and future ones.
- **The order on a phone.** Big Start and Stop buttons, Finish below the
  signature, the
  customer's phone as a tap-to-call link, the address with an Open the
  route link (a plain maps URL, no API key), the request, work notes,
  photos as a gallery, and the signature pad.
- **Planning.** Another start keeps the duration, also for several orders at
  once. The order warns when a worker is off or has another order at that
  time, and when the location has no address; planning goes on. A holiday
  anywhere in the plan refuses it: one of the company, or of the worker's own
  working schedule. It names the day. An order planned before the holiday was
  entered can still be given to somebody else. Without a
  worker or a start it is New again, and a duplicate is a next visit without a
  plan. Who gets an order, or is taken off one while their clock runs, gets a
  message. The filters Late, Working now, To invoice and Done without time say
  what is left.
- **All technicians next to each other**, with the Gantt view of
  [odoo-open-planning](https://github.com/pantalytics/odoo-open-planning)
  (`pan_web_gantt_resource`). `pan_field_service_timeline` then installs itself:
  Planning under Operations, and a timeline after the calendar. A day, a week or a
  month with a row per worker and one for what is Unassigned, working hours and days
  off in grey, planned hours next to the hours there are. Drag an order to another
  time or worker, pull its start or end, or click an empty spot for a new or an
  unplanned one. What was started, signed or closed stays where it is.
- **From an online appointment**, with
  [odoo-open-appointments](https://github.com/pantalytics/odoo-open-appointments).
  `pan_field_service_appointment` then installs itself: Create Work Orders on an
  appointment type, with an order type, team and template. Every booking is one work
  order, with the customer, the location, the time, the colleague as worker and the answers.
  Moved or cancelled on one side it is on the other, and the customer gets the mail of the
  appointment, once. What was started, signed or closed stays, and the planner gets an
  activity. Work orders take the time of their workers online, whether they came from an
  appointment or not.
- **Visits that come back.** Recurring on the work order: every so many days, weeks
  (on which days), months or years, forever, until a date or a number of times. The work
  orders are made ahead, three months unless Settings, Field Service says otherwise, by a
  daily job. The days are counted from the first visit, at the same time on the clock in
  summer and winter; the 31st is the last day of a shorter month. Each visit is made once,
  whatever happened to it. They get what the order says (customer, workers, duration, type
  and its worksheets, equipment, tags, project), not its times, photos, materials or
  signature. A change is for this visit, or for this and the later ones; another rhythm is
  always from this visit on. What was started, signed or closed never changes. Cancel Order
  asks which, and Operations, Recurring visits lists every series, with Stop. A visit on a
  holiday is made, and who set it up gets an activity to plan another day (filter On a
  holiday). A worker gets one message for a series, not one for every visit.
- **A map.** Work orders on a map, under Operations and as a view of the orders:
  a colour per worker, numbered by time, with a line from stop to stop. A
  technician has it in My work today, with the list below it. Route in Google
  Maps opens all stops in order, Navigate goes to one. The straight line is no
  road: Google Maps knows the roads.
- **Addresses are looked up.** Odoo's geolocation looks up where a location is
  when somebody opens the map, in the background. An address that is not found
  is said on the order and the location and has a filter. Correct the address, or move the pin.
  A place somebody typed or moved stays until the address changes.
- **Start and Stop.** One order at a time, and a clock per person: two people
  on one order each have their own. Start sets the actual start and moves the order to In
  progress; Stop records the end and adds the time to Time worked, so a
  break in between does not count. Only Start and Stop set the time: a
  technician cannot write hours onto an order, and an order closed any
  other way (OCA's Complete, Cancel, a drag on the kanban) stops a running
  clock first. A clock that ran more than 12 hours, or through the night, asks
  when you stopped; closed by the office it adds no time and leaves a note. So does giving a running order to somebody else, or the worker
  another user, and archiving who started it: the time so
  far is of the one who started it. With `hr_timesheet` installed, every
  Stop also writes a timesheet line for the technician's employee, on the
  order's project (OCA `fieldservice_project`) or a Field Service project
  made the first time it is needed, so Start asks for that employee.
  Without `hr_timesheet` nothing changes.
- **One number to correct.** Time worked and the timesheet lines of Start and
  Stop are the same hours. Correct or delete a line in Timesheets and Time
  worked on the order follows; correct Time worked on the order (Execution, a
  dispatcher) and its timesheet line follows. An order with several lines is
  corrected in Timesheets, where you see whose hours they are. So who may
  change a timesheet line changes what is billed.
- **Materials.** The technician adds products from Odoo's product catalog, or
  a line at a time, on the phone. They are on the report and on the invoice,
  once. With Inventory (`stock`) Done takes them out of the technician's default
  warehouse (their van; a field of Odoo on the user), or else the company's.
  Lots and serial numbers are typed, scanned or picked, and those numbers leave
  the stock; without a number, or with one the stock does not know, it waits as a
  delivery for the office. What
  left the stock is read from those deliveries and their returns, so correcting
  a quantity moves only the difference, and a cancelled or deleted order gives
  its materials back. Materials on an invoice stay until that is credited.
  A material has the price of the customer's pricelist (with Sales) or the
  sales price of the day it was added, and the office can give another price
  and a discount. Technicians see no prices. Materials from another system
  come in with `with_context(pan_material_import=IMPORT)` as superuser
  (`models/importing.py`): no delivery and no note of today.
- **Quotation for extra work.** With Sales, New Quotation on a work order makes
  one for the same customer and address; the order counts them, and Work Order in
  the Actions menu of the quotation goes back. The other way round OCA
  `fieldservice_sale` makes a work order of a product that is sold; it gets the
  product as its subject. OCA needs a Service Location on that quotation and a
  seller with Field Service / User.
- **Analysis.** Reporting > Work Orders Analysis for the manager: number, planned
  and worked hours, on time or late (started more than 15 minutes after the
  planned time), hours and materials invoiced or still to invoice, by worker,
  type, customer, stage and month.
- **Sign.** The customer signs for the time as well, so Sign first stops every
  clock on the order and shows the time worked. A clock that was forgotten asks
  when the work stopped before anybody signs. After the signature no clock
  starts until it is removed.
- **A bad connection.** A press or a save that arrived while its answer got lost can be
  done again: materials, photos, hours, the signature and the report are there once,
  and the screen shows how it is now. Notes are saved before the camera opens. Without a
  connection what you typed waits on the screen.
- **Without a connection.** Work offline on My work today opens a page of its own,
  `/field-service/today`, that also opens cold: the orders of last week, the coming week and
  those without a time, with address, notes, materials, photos and worksheets. Start, Stop,
  notes, materials, photos, answers, the signature, Finish and Can't do wait on the phone and
  are sent in order when the connection is back, each once, through the same checks as the
  normal screen. What the server refuses stays on the phone until the technician discards it.
  It needs **https** (or localhost): without it browsers keep no page. Add it to the home
  screen; on an iPhone that is an app of its own, so log in there once, with a connection.
  Safari has no sending in the background: open the page to send. Another worksheet, a photo
  the office added in full size and products beyond the first 500 need a connection.
- **Finish.** Needs the customer's signature and name, or Finish without
  signature with the reason, which the report shows. What is signed stays.
  Before Finish nobody changes the notes, materials, photos or time under a
  signature: Remove signature is one click, leaves a note, and the customer signs
  again. After Finish a technician changes nothing; the office may correct, and
  each correction leaves a note with the old and the new value. The same goes
  for the files: the signature, the photos and the report. A technician
  does not set the stage by hand. Stops a running
  clock when there is no signature, closes the order (Done), renders the work order report (what was
  asked, what was done, the time, the photos, the signature) and posts it
  on the order to the customer's address, so the customer gets it by mail.
  A customer without an email address gets nothing, and the order says so. It says so too when
  the report could not be made; Finish does not wait for that.
- **Can't do.** For who is on the order. Asks why, and gives the order back to
  the planner: New again and without a plan, or to the colleague who is also on
  it. An order with hours cannot be deleted, only cancelled.
- **Create invoice.** Every hour worked, as last corrected, is billed once: on
  the sales order its timesheet line is on (`sale_timesheet`), or else by
  Create invoice, which offers what is not on an invoice yet. An order made by a
  sales order (OCA `fieldservice_sale`) was sold there: here only its materials. So a Done order
  offers its extra hours after it was reopened, and hours that came back with
  a credit note. A draft invoice counts, a draft credit note not yet; a credit
  note at a lower price is a discount and gives no hours back. Hours that are
  on such an invoice cannot go on a sales order until it is credited, and
  hours corrected down after their invoice take a credit note, which you make.
  To bill less than was worked, change the price or the discount, not the
  quantity: the rest of the hours would be offered again. It uses the
  product Field service work (the first time it asks for your hourly rate),
  to the customer's invoice address. The
  invoice lines are linked through `fieldservice_account`, so the order's
  Invoices button and the invoice's Field Service button work as OCA built
  them. A field service user reads the invoice lines of work orders; other
  journal items, and linking an invoice to an order, take a right in Invoicing.
  Who has that right and none in Field Service finds the Done orders under
  Invoicing, Customers, Work orders: what was done, the time and the materials,
  to read and to invoice, nothing else.
- **Sales tax.** Field service work gets the default sales tax of every
  company: at install, or when a chart of accounts brings one later. A tax that
  you set stays. When the work or a material has no sales tax and the company
  has a default one, Create invoice asks first: Set the tax, or Invoice without
  tax. The fiscal position of the customer does the rest, reverse charge
  included. Work in your own country for a customer abroad is taxed at home:
  the location is the delivery address on that invoice.
- **Pick the customer.** A work order asks for the customer, any contact. The
  service location that OCA needs follows: the customer's only one is filled
  in, of several you choose, and a customer without one gets it when the order
  is saved, at their own address.
- **A work order from a contact.** Contacts, Actions, New work order opens
  an order at that contact's address. OCA needs a service location for it;
  it is made the first time, and the contact stays what it was. An order has
  a Subject next to its number.
- **The customer.** Work Orders on the portal: the planned and done orders of the
  customer and of who is the contact at the location, with the report and its PDF. When
  nobody is home the technician finishes with Ask the customer to sign, or the office
  presses Ask to sign: the customer gets a link by mail and signs online, under the same
  rules as on the phone. On my way sends the technician's name and time, by text message
  when Odoo's SMS is installed and else by mail. Send appointment mails the time with a
  calendar file; Settings, Field Service, Mail appointments (off) does it on every plan,
  move and cancellation, and for recurring visits on the first: the others from the order.
- **Dutch.** All words of this app, and those of OCA's `fieldservice`,
  `fieldservice_account` and `base_territory`, which have no Dutch of their own. The
  report, the mail with it and the invoice line of the hours are in the language of the
  customer, or else that of the company. A technician gets a message in their own
  language. A stage or team you named yourself keeps its name when the Dutch comes in.
- **Worksheets.** With `pan_field_service_worksheet`, which a new install brings along, a company makes its own questions
  per kind of work: yes or no, text, numbers with limits, dates, choices, photos and
  signatures. A question can wait for the answer to an earlier one: Leak found? Yes, then where,
  and a photo. An order gets the worksheets of its type. The technician fills them in on the
  phone, required ones before the customer signs, and they are on the report in the
  customer's language. What was signed stays, and what was typed without a connection waits
  in the browser. See [docs/WORKSHEETS.md](docs/WORKSHEETS.md).
- **Work orders from a ticket.** With a helpdesk next to it (OCA
  `helpdesk_mgmt`, which Helpdesk Pro builds on), the small module
  `pan_field_service_helpdesk` installs itself. A ticket has Create work order:
  an order at the ticket's customer, or at the delivery address the ticket is
  for, with its subject and description. The ticket shows its work orders, the
  order shows its ticket. Pressed in two tabs or by two people it makes one
  order; pressed again on a ticket that shows its order it makes a second.
  Merged with Helpdesk Pro, the order goes with the ticket. Several tickets at
  once go through Actions in the list. No dependency on a helpdesk: without one
  nothing of this is there. With OCA `helpdesk_mgmt_fieldservice` installed
  the order is also linked to the ticket through its `ticket_id`.

## Updating from 19.0.1.6.2 or before

Where this module was installed before the chart of accounts, the hours went
on the invoice without sales tax. The update sets the tax on Field service work
when it never had one, and leaves it alone when somebody took it off. It
changes no invoice: a note on the contact of the company, and the log, name the
draft and posted invoices of work orders that have no sales tax.

## Updating from 19.0.1.4.0 or before

The update makes the stages everybody's in a database where another company
had its own, and links credit notes to the orders of their invoices. Where
Time worked and the timesheet lines of Start and Stop differ, it takes the
corrected line when it is certain that one was corrected, and otherwise
changes nothing; both ways the order gets a note with the two numbers. When
more is billed than was worked, the note names the invoices. Look for those
notes before you invoice.

## What Create invoice does not see

- An invoice you cancel, replace by a new one and then set back to draft bills
  its hours twice, also when the hours went to a sales order in between.
- An invoice line you delete and type again by hand loses its link to the
  order, and its hours are offered again.
- Hours typed by hand on an order without a clock and also in Timesheets on a
  project with a sales order are billed in both.
- Hours corrected down after they were invoiced need a credit note, which you
  make.

## What the map sends to others

Nothing before somebody opens a map, unless Settings, Field Service, Map says With
every work order.

- The address of a location, without a name, goes from your Odoo server to the
  geolocation service of Odoo's settings: OpenStreetMap's Nominatim unless you chose Google. One
  address per second at most, and each address once.
- The browser gets the pictures of the map from OpenStreetMap, which then sees
  the IP address of who looks, the address of your Odoo and which part of the map it
  is. Settings has another server, or None.
- Google gets the addresses of the stops when somebody presses Navigate or Route
  in Google Maps.

OpenStreetMap's servers are for modest use. A large company takes a map server
of its own in Settings, and a Nominatim of its own with the system parameter
`pan_field_service.geocoder_url`.

## Layout

| Path | What |
|---|---|
| `pan_field_service/models/fsm_order.py` | Phone and route; the stage an order starts in; Scheduled; My work today |
| `pan_field_service/models/fsm_order_customer.py` | The customer on an order, and the location that follows |
| `pan_field_service/models/fsm_order_timer.py` | Start, Stop, Time worked and the timesheet line |
| `pan_field_service/models/pan_fsm_clock.py` | A running clock of one person |
| `pan_field_service/models/fsm_order_signed.py` | What was signed stays, and the notes of corrections |
| `pan_field_service/models/fsm_order_resend.py`, `pan_fsm_resend.py`, `static/src/my_work/photos.js` | What a phone sends twice on a bad connection, and saving before the camera |
| `pan_field_service/models/ir_attachment.py` | The files of a signed order |
| `pan_field_service/models/fsm_order_plan.py` | Planning: dates, warnings, messages to workers |
| `pan_field_service/models/fsm_order_repeat.py`, `fsm_order_repeat_holiday.py`, `pan_fsm_repeat.py`, `repeat_dates.py`, `wizard/pan_fsm_repeat_stop.py` | Visits that come back: on the order, on a holiday, the series and its daily job, the days, cancel or stop |
| `pan_field_service/models/fsm_order_map.py`, `pan_map_view.py`, `static/src/map/` | The map view, its orders and places |
| `pan_field_service/models/res_partner_geo.py`, `res_config_settings.py` | Looking up addresses, and the settings of the map |
| `pan_field_service/static/lib/leaflet/` | Leaflet 1.9.4, unchanged, BSD-2-Clause |
| `pan_field_service/models/fsm_order_material.py`, `pan_fsm_material.py` | Materials and their delivery |
| `pan_field_service/wizard/pan_fsm_finish.py` | When did you stop, and why nobody signed |
| `pan_field_service/models/account_analytic_line.py` | A corrected timesheet line, and hours that are invoiced already |
| `pan_field_service/models/fsm_order_invoice.py` | Create invoice: what is left to bill |
| `pan_field_service/models/res_company.py`, `product_product.py`, `wizard/pan_fsm_no_tax.py` | Sales tax on the hours, and the question when it is missing |
| `pan_field_service/models/account_move_line.py` | Credit notes belong to the order too; what counts as hours |
| `pan_field_service/models/fsm_order_finish.py` | Finish and the report mail |
| `pan_field_service/controllers/portal.py`, `models/fsm_order_portal.py` | The portal, the link and signing online |
| `pan_field_service/models/fsm_order_message.py`, `wizard/pan_fsm_finish_customer.py` | On my way, appointments, asking to sign |
| `pan_field_service/models/fsm_person.py` | The User of a worker |
| `pan_field_service/i18n/`, `i18n_extra/`, `own_texts.py`, `hooks.py` | Our Dutch, that for OCA's screens, and keeping the names somebody gave |
| `pan_field_service/models/languages.py`, `oca_words.py` | Which language a reader gets, and what OCA's code says in Dutch |
| `pan_field_service/models/fsm_stage.py` | The stages and the team, set up once at install |
| `pan_field_service/models/fsm_order_helpdesk.py` | The helpdesk seam |
| `pan_field_service_helpdesk/` | The buttons and links between a ticket and its work orders, installs itself |
| `pan_field_service_worksheet/` | Worksheets, [docs/WORKSHEETS.md](docs/WORKSHEETS.md) |
| `pan_field_service_timeline/` | The timeline of all technicians, installs itself next to `pan_web_gantt` |
| `pan_field_service_appointment/` | Work orders from online appointments, installs itself next to `pan_appointments` |
| `pan_field_service_offline/` | Work offline, installs itself: `models/fsm_order_take.py` what a phone sends, `fsm_order_moment.py` when it was pressed, `static/src/shared/` the queue, `static/src/app/` the page |
| `pan_field_service/models/pan_fsm_photo.py` | Photos |
| `pan_field_service/views/fsm_order_views.xml` | The phone kanban and form, the office form additions |
| `pan_field_service/views/fsm_order_invoice_views.xml` | Work orders in Invoicing, for the bookkeeper |
| `pan_field_service/report/work_order_report.xml` | The work order report |
| `pan_field_service/security/` | The Technician group and its rules |

## Checks

```bash
tools/ci_test.sh
OCA_FIELD_SERVICE=/path/to/field-service OCA_HELPDESK=/path/to/helpdesk \
  ODOO_SRC=/path/to/odoo ODOO_PYTHON=/path/to/python tools/ci_test.sh
```

The scenarios are in [docs/SCENARIOS.md](docs/SCENARIOS.md), those in the
browser run against a throwaway database:

```bash
ODOO_URL=http://127.0.0.1:8069 ODOO_PSQL="psql -U odoo mydb -c" tools/e2e/run.sh
```

Several databases: one with only this module and its dependencies (with
OCA fieldservice's own tests), one with `hr_timesheet`,
`sale_timesheet`, `sale_stock` and OCA `helpdesk_mgmt`,
`helpdesk_mgmt_fieldservice`, `fieldservice_project` and `fieldservice_sale`
added, so the timesheet line, stock, hours on a sales order and the helpdesk are tested
both ways, one where the module comes in over a Field Service in use, a
manager deletes everything the setup made, and an update follows: it does not
stop, brings nothing back and mails nobody, one with only the worksheets, for two
people or two daily jobs at the same moment and an uninstall with worksheets in use, and those of the timeline and of the appointments.
The timeline needs a checkout of odoo-open-planning, `OPEN_PLANNING=/path`, the appointments one of
odoo-open-appointments, `OPEN_APPOINTMENTS=/path`; without it, and without a branch 19.0 to clone, the
script says that it was not run. Last run against OCA/field-service
`a24a071f`.

## What changed in 19.0.1.9.0

- Visits that come back, a map of the day with its route, a page for the customer to follow and sign an
  order, products from a catalog with lots, prices and a quotation for extra work, and an analysis.
- New modules beside it: working without a network (`pan_field_service_offline`), all technicians on a
  timeline (`pan_field_service_timeline`) and orders from online appointments
  (`pan_field_service_appointment`). They install themselves in a new database. After an update of an
  existing one, install them once in Apps.
- Worksheet questions can depend on an earlier answer.
- The form on the phone waits for the order itself and no longer shows what the browser kept from last
  time: what somebody typed in that moment got lost. Without a connection the form does not open; the page
  for work without a network does.

## What changed in 19.0.1.8.5

For who uses `pan_field_service` alone:

- Repaired: a signature was thrown away when the connection went while the customer
  signed, and a name typed after the signature was saved got lost.
- The place to sign also opens without a connection, once the order was open with one.
- Closing the page without a connection asks first when something is not saved, and Save
  and the other buttons say each time that there is no connection.
- Discard asks first, and then shows the order as it is now. When a colleague let the
  customer sign meanwhile, the technician reads that.
- Every photo becomes a JPEG or stays a PNG, so the report shows it. A broken picture or a
  file that is none is refused.
- On a phone Save and Discard are larger, and messages come at the bottom.

## Not there yet

What Odoo Enterprise's Field Service has and this does not:

- Scanning with the camera of the phone: a scanner that types works. A sales
  order line makes a work order with OCA `fieldservice_sale`.
- A next visit that is made only when the last one is done. Visits are made ahead.
- Other languages than English and Dutch.

## Known in OCA fieldservice

- A few errors in its code stay English in Dutch: two stages with one sequence, a wrong
  colour code, a location in itself, and converting a contact twice.
- It takes anybody's day off for a holiday and refuses the plan. Here only a
  holiday of the working schedule of who does the work is refused, also when it
  covers a part of the plan, and Settings, Field Service, Allow FSM
  Orders to be scheduled during holidays switches that off.
- It asks for its stages New, Completed and Cancelled by name, and an update
  makes one that is gone again. So those three are archived here, not deleted.

## What the tests do not cover

- The PDF itself. In test mode Odoo renders reports as HTML (no
  wkhtmltopdf on the test image), so the tests check that Finish attaches
  the report and mails it, not how the PDF looks. Looked at by hand, with
  one and four photos and a signature.

## Licence

LGPL-3.0 (see LICENSE). OCA's field service modules are AGPL-3.0 and are
used as dependencies, never copied. Leaflet in
`pan_field_service/static/lib/leaflet` is BSD-2-Clause. Nothing here is taken from Odoo
Enterprise.

Written by Rutger's AI agent (Pantalytics), not reviewed by a human.
