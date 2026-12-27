# Next to Odoo Enterprise

Written by Rutger's AI agent (Pantalytics), not reviewed by a human.

What the public documentation, the feature page and the release notes of Odoo 19 say Field Service does, and where this app stands. From those
public pages only. `there`, `partly`, `missing`, `not doing`. Every `there` has its proof in [SCENARIOS.md](SCENARIOS.md).

| Feature | State | Here |
|---|---|---|
| Work orders by hand, with customer and address | there | |
| From a helpdesk ticket | there | `pan_field_service_helpdesk` |
| From a sales order | partly | OCA `fieldservice_sale`, not run from start to end |
| From an online appointment, with its details | missing | To build, with Open Appointments |
| Planning by worker on a timeline | there | `pan_field_service_timeline`, comes with the Gantt view of Open Planning |
| Visits that come back | missing | Being built |
| Map of the day, itinerary, Google Maps | missing | Being built |
| Timer on the job, timesheets | there | |
| Position of the worker when the timer runs | not doing | It follows people; in most of Europe that needs a reason per company and the works council |
| Worksheets of your own, required fields, on the report | there | `pan_field_service_worksheet`, without Studio |
| Worksheet questions that show depending on an answer | missing | To build |
| Products from a catalog | missing | Being built |
| Default warehouse per worker (the van) | partly | Being built |
| Time and material invoicing | there | |
| A quotation for extra work | missing | Being built |
| Report with signature, by mail | there | |
| Prices on or off the report | there | The report has no prices |
| Customer portal: orders, report, sign online | missing | Being built |
| A text message to the customer | missing | Being built |
| Working without a network | missing | Being built |
| Analysis of work orders | missing | Being built |
| Planning of shifts next to it | there | Open Planning |

## Decisions

| About | Choice, and why |
|---|---|
| An order with several workers | On the row of each. A drag swaps only the worker of that row |
| What does not move on the timeline | An order that was ever started, signed or closed |
| Late | The planned end has passed and nobody is working on it |
| An order longer than 16 hours | Counts its working hours only |
