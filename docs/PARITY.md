# Next to Odoo Enterprise

Written by Rutger's AI agent (Pantalytics), not reviewed by a human.

What the public documentation, the feature page and the release notes of Odoo 19 say Field Service does, and where this app stands. From those
public pages only. `there`, `partly`, `missing`, `not doing`. Every `there` has its proof in [SCENARIOS.md](SCENARIOS.md).

| Feature | State | Here |
|---|---|---|
| Work orders by hand, with customer and address | there | |
| From a helpdesk ticket | there | `pan_field_service_helpdesk` |
| From a sales order | there | OCA `fieldservice_sale`. The seller picks the location and needs Field Service / User |
| From an online appointment, with its details | there | `pan_field_service_appointment`, next to Open Appointments. The booking tells the customer about every change; what was begun stays and the planner gets an activity |
| Planning by worker on a timeline | there | `pan_field_service_timeline`, comes with the Gantt view of Open Planning |
| Visits that come back | there | Made ahead. Not: the next one only when the last is done |
| Map of the day, itinerary, Google Maps | there | Straight lines between the stops; Google Maps gives the roads |
| Timer on the job, timesheets | there | |
| Position of the worker when the timer runs | not doing | It follows people; in most of Europe that needs a reason per company and the works council |
| Worksheets of your own, required fields, on the report | there | `pan_field_service_worksheet`, without Studio |
| Worksheet questions that show depending on an answer | there | On a phone, without a network, on the report and in the signature: a hidden question is not asked and not printed |
| Products from a catalog | there | Lots and serial numbers by a scanner that types, not the camera |
| Default warehouse per worker (the van) | there | |
| Time and material invoicing | there | |
| A quotation for extra work | there | |
| Report with signature, by mail | there | |
| Prices on or off the report | there | The report has no prices |
| Customer portal: orders, report, sign online | there | |
| A text message to the customer | there | On my way by text or mail; the appointment itself by mail, off until a company turns it on |
| Working without a network | there | `pan_field_service_offline`. Not tried on a real phone |
| Analysis of work orders | there | For the manager |
| Planning of shifts next to it | there | Open Planning |

## Decisions

| About | Choice, and why |
|---|---|
| An order with several workers | On the row of each. A drag swaps only the worker of that row |
| What does not move on the timeline | An order that was ever started, signed or closed |
| Late | The planned end has passed and nobody is working on it |
| An order longer than 16 hours | Counts its working hours only |
| Visits that come back | Our own `pan.fsm.repeat`, not OCA `fieldservice_recurring`: there the dates drift from the last order, the 31st is skipped, it takes three setup screens, and one refused order stops the job |
| When visits are made | A daily job, three months ahead, counted from the first visit. On a holiday the visit is made and who set it up gets an activity |
| What a customer hears of a series | The visit that was planned. A later one when the office sends it, and its changes from then on |
| The portal | Our own, not OCA `fieldservice_portal`: that one gives customers read rights on the model and has no report or signing. For the owner or contact of the location and their company |
| Signing online | Only for a finished order that was sent to be signed, and only on the report that was read. The link ends when the order is cancelled or the customer changes |
| Without a network | A page of its own, as Odoo's web client cannot start without one. What was pressed goes through the normal buttons later, once, at the moment it was pressed |
| The office changed the same thing meanwhile | Nothing is overwritten: the technician chooses. When it is something the customer signed for, the customer signs again |
| Late, in the analysis | Started more than 15 minutes after the plan, or not started by then |
| A material without its serial number | Can be used: the office fills it in at the delivery |
| Prices on a material | The office sets them; a technician does not see them |
| Addresses on the map | Looked up by Odoo's geolocation when somebody opens the map, one a second, without a name. A company can turn it off or use its own server |
| An address found only as a town | Counts as not found: a pin in the middle of a town sends a technician to the wrong door |
| Moving a pin | The office only |
| Cancelled, on the map and the timeline | Closed in a stage that is not to invoice, as on the portal. A stage of your own for work that was done, like warranty, needs Invoiceable on |
| Signed, but the picture is lost | Counts as signed. To sign again the office opens the order again first |

## Bringing data in from Enterprise

For who writes the import. Names on the left are Odoo's, on the right ours. Import as superuser; contexts:
`pan_material_import` (README), `pan_worksheet_import` (`docs/WORKSHEETS.md`), `pan_appointment_import`.

| From | To |
|---|---|
| `project.task` with `is_fsm` | `fsm.order` |
| `planned_date_begin`, `date_deadline` | `scheduled_date_start`, `scheduled_date_end` |
| `user_ids` | `person_id`, and `person_ids` for more than one |
| `project.task.recurrence`, `recurrence_id` | `pan.fsm.repeat` (`repeat_interval`, `repeat_unit`, `repeat_type`, `repeat_until`), `pan_repeat_id` |
| `sale.order.line` of the task | `pan.fsm.material`: `quantity`, `price_unit`, `discount`, `lot_name` |
| Pickings, quotations, invoice lines of the task | `pan_delivery_ids`, `pan_quotation_ids`, `account.move.line.pan_fsm_material_id` |
| `res.users.property_warehouse_id` | The same |
| `partner_latitude`, `partner_longitude`, `date_localization` | The same. Leave `pan_geo_state` empty |
| Signature, its name and its moment | `signature`, `signed_by`, `signed_on` |
| Worksheet templates, with their conditions | See `docs/WORKSHEETS.md` |
| The order of an appointment | `pan.appointment.booking.work_order_id`, one per booking; on the type `create_work_order`, `work_order_type_id`, `work_order_template_id` |

- Leave out `access_token`, and leave `pan_portal_*`, `pan_sign_asked_*` and `pan_told_*` empty: a customer
  gets a new link when somebody sends one. Imported orders are on the portal at once.
- Name the modules that install by themselves in the list to install: `-u` on a database that is there does not
  add them.
- Not run with the data of a real Enterprise database.
