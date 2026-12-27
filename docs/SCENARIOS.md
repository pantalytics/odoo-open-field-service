# Scenarios

What people do with Field Service, what should happen, and what checks it.
`unit` is a test in `pan_field_service/tests/` or that of another module here (the name
after it), `browser` a scenario in `tools/e2e/` (E engineer, S signature, C customer, P planner, W, X and B worksheets, T timeline, A appointments, O offline, M map, 46x materials, L load; one command:
`tools/e2e/run.sh`). `✗` is not run or not there, with the reason.

## Planning (planner at a desk)

| # | Who | What | Expected | Checked by |
|---|---|---|---|---|
| 1 | planner | New order on the form with customer, worker and start | A number, stage Scheduled, no actual start | browser P01 |
| 2 | planner | Clicks an empty slot in the calendar | The form opens with that time; the number is not the subject | browser P02, unit test_the_calendar_makes_no_order_named_after_the_work |
| 3 | planner | Drags an order to another time | Moved, takes as long as before | browser P03, unit test_moved_it_takes_as_long |
| 4 | planner | Changes start, duration or worker of several orders in the list | All of them change, each with its own duration | unit test_several_at_once |
| 5 | planner | Plans a worker who has another order then | A warning with the other order, before saving; it can be saved | browser P04, unit test_double_booked |
| 6 | planner | Plans the next order right after the one before | No warning | unit test_double_booked |
| 7 | planner | Plans a worker who has a day off | A warning that does not say why they are off | unit test_an_absent_worker |
| 8 | planner | Plans while some other employee has a day off | Nothing stops it | unit test_somebody_elses_day_off_stops_nobody |
| 9 | planner | Plans on a holiday of the company, or over a part of one | Refused with its name and its own day; a holiday of another working schedule than the worker's stops nothing | unit test_a_holiday_in_the_plan, test_it_names_the_day_of_the_holiday, test_a_holiday_of_another_working_schedule |
| 10 | planner | Gives the order to a technician | The technician gets a message with when and where, once | unit test_the_technician_hears_it |
| 11 | planner | Takes the worker or the time off | The order is New again, not Scheduled | unit test_without_a_worker_it_is_new_again |
| 12 | planner | Duplicates a finished order for the next visit | No plan, no notes, no times | unit test_a_copy_is_the_next_visit |
| 13 | planner | Changes the plan of an order that was started | The actual start stays | unit test_planning_leaves_the_actual_start |
| 14 | planner | Plans work of three days | On My work today every one of them | unit test_a_job_of_several_days_is_there_every_day |
| 15 | planner | Drags an order to Done on the board | Refused by OCA with a sentence, the order stays | browser P06 |
| 16 | planner | Looks for a customer, a subject or a number in the search bar | Found by Enter | unit test_search_finds_the_subject_and_the_customer |
| 17 | planner | Looks for late orders, or who is working now | The filters Late and Working now | unit test_the_filters_late_and_working_now |
| 18 | planner | Opens an order of a worker who was archived | It opens | browser P11 |
| 19 | planner | Plans a visit that comes back every month | Orders are made ahead | browser R02, R07, unit test_the_job_goes_on_and_makes_each_once; more in 300 to 318 |
| 20 | planner | Sees all technicians next to each other, or the day on a map | The timeline, 330 to 352; the map, 360 to 379 | browser T01, M04 |
| 21 | planner | Opens the calendar and the board with 2000 orders | Within 8 seconds | browser L01, L02, L03 |
| 22 | planner | Two planners change one order at the same time | The last one wins, the log shows both | ✗ standard Odoo, not run |
| 122 | planner | Gives an order to somebody else after a holiday was entered on its day | It can, with a warning; another date on a holiday is refused | unit test_planned_before_the_holiday_was_known |
| 515 | technician | Over RPC: material or a photo onto the order of another, or another location, time or worker on their own | Refused | unit test_nothing_goes_to_an_order_of_somebody_else, test_who_pays_when_and_who |
| 516 | planner | Deletes a work order while the customer has an appointment for it | Refused: cancel first. Booked again after that there is a new order | unit test_not_deleted_under_an_appointment, test_booked_again_after_the_order_was_deleted |
| 522 | technician who sells as well | Changes the delivery date of a sales order | Their visit moves along (OCA); the visit itself they cannot move | unit test_the_delivery_date_moves_the_visit |
| 517 | customer, office | Signs at home while the office has its own dialog to sign open | The signature of the customer stays, the office reads that it is signed already | unit test_the_office_after_the_customer |
| 123 | manager | Deletes an order that has hours | Refused: cancel it | unit test_with_hours_it_is_not_deleted |

## The timeline (`pan_field_service_timeline`, with the Gantt view of odoo-open-planning)

| # | Who | What | Expected | Checked by |
|---|---|---|---|---|
| 330 | planner | Opens Planning under Operations, or the timeline after the calendar in All Orders | This week, a row for every worker, also without work, and one for Unassigned | browser T01, T12, unit test_everybody_has_a_row |
| 331 | planner | Drags an order to another time | Moved, as long as before; over the change of the clock too | browser T02, unit test_to_another_time, test_over_the_clock_change |
| 332 | planner | Drags an order to another worker, or to Unassigned | The worker changes and hears it | browser T02, unit test_to_another_worker, test_to_nobody_and_back, test_the_worker_hears_it |
| 333 | planner | Pulls the start or the end of an order | The other side stays | browser T03, unit test_one_side |
| 334 | planner | Clicks or drags over an empty spot, and New | The form with the worker, the start and the length | browser T04 |
| 335 | planner | Clicks an empty spot and picks an unplanned order | Planned there with its own length | browser T05, unit test_an_unplanned_order |
| 336 | planner | Drops an order on a worker who has another one, or a day off | It is done, with a message; both orders are marked | browser T06, unit test_double_booked, test_under_a_long_one, test_a_day_off |
| 337 | planner | Drops an order on a holiday | Refused with the name of the holiday, the order goes back | browser T07, unit test_a_holiday, test_a_holiday_of_who_had_it |
| 338 | planner | Drags an order that was started, signed or closed | It stays, also over RPC | browser T08, unit test_started_signed_or_closed |
| 339 | planner | Drags an order a colleague changed meanwhile | Refused, and the screen is up to date | browser T09, unit test_somebody_else_was_first |
| 340 | planner | Looks who is working, late or off | Running is green with a play sign, late is red, days off are grey without the reason | browser T08, T10, unit test_late_and_running, test_a_day_off_says_no_reason |
| 341 | planner | Compares planned hours with the hours of a worker | Per row, by the schedule of their login, their employee, the worker or the company; closing days and days off count | browser T10, unit test_by_the_calendar_of_the_company, test_by_the_calendar_of_the_worker, test_a_closing_day, test_an_employee_without_a_login, test_planned_hours |
| 342 | planner | Has an order of several workers and days | On the row of each; dragged from one row only that worker changes | browser T11, unit test_several_workers_and_days, test_one_of_several_workers, test_onto_a_worker_who_is_on_it |
| 343 | planner | Clicks an order | Customer, times, address, phone, workers and a button to the form | browser T12 |
| 344 | planner | Searches for one worker | Only their row | unit test_a_search_for_a_worker, test_search_by_worker |
| 345 | technician | Opens the timeline of All my work | Their own orders, no other's hours or days off; nothing moves, also over RPC | browser T13, unit test_a_technician_sees_their_own, test_only_the_office_drags |
| 346 | planner | Has several companies | Workers and orders of the companies they have on; an order whose worker is of another company shows, and a drag keeps that worker | unit test_another_company, test_a_worker_of_a_company_out_of_reach, test_a_drag_keeps_who_is_out_of_reach |
| 347 | planner | Opens Planning on a phone | The day; week and month can be chosen | browser T14, unit fsm_timeline.test.js |
| 348 | planner | Opens a month with 60 workers and 2000 orders | Within 2 seconds on the server | by hand: 1.0 to 1.5 s; unit test_a_month_is_a_few_queries |
| 349 | planner | Works in Dutch | Dutch | unit test_every_string_of_the_timeline_has_dutch, test_the_timeline_is_dutch |
| 350 | manager | Installs Field Service without the Gantt view, and that one later | No timeline, then it comes by itself | `tools/ci_test.sh` timeline |
| 351 | manager | Uninstalls the timeline, or the Gantt view | The screens of Field Service open, the orders stay as they were | `tools/ci_test.sh` timeline |
| 352 | planner | Moves an order by touch on a phone | Not by accident: it is planned in the form | ✗ the drag by touch was not run |

## Visits that come back

| # | Who | What | Expected | Checked by |
|---|---|---|---|---|
| 300 | planner | Switches on Recurring on a new order | The next visits show before saving, and are there after it, Scheduled | browser R01, R02, unit test_on_the_form |
| 301 | planner | Repeats a visit of the 31st every month, or of 29 February every year | The last day of a shorter month, and the 31st again after it | unit test_the_31st, test_another_time_keeps_the_31st |
| 302 | planner | Has a series at nine through March and October | Nine o'clock before and after the clock changes | unit test_nine_o_clock_is_nine_o_clock, test_the_hour_that_is_skipped_or_there_twice |
| 303 | planner | Moves, cancels or deletes one visit | The others stay, and the job does not make it again | browser R03, unit test_what_happened_to_a_visit_makes_no_second_one, test_this_visit_only |
| 304 | planner | Changes this and the later visits | The later ones and those still to come; the earlier, started, signed and closed ones stay | browser R04, unit test_this_and_later |
| 305 | planner | Moves this and the later visits to another day or time | All of them, a weekday goes along | unit test_another_time_and_another_weekday |
| 306 | planner | Changes the rhythm or the end | The visits there are go to the new days, too many are cancelled, none twice | browser R05, unit test_another_rhythm, test_fewer_and_more_of_a_number |
| 307 | planner | Cancels a visit of a series | This one, or this and the later ones; pressed twice does it once | browser R06, unit test_cancel_this_or_later |
| 308 | planner | Stops a series from the list Recurring visits | The planned visits are kept or cancelled | browser R07, unit test_stop |
| 309 | planner | Has a visit on a holiday | It is made, with an activity to plan another day until it is moved; the rest goes on | unit test_the_visit_is_made_and_the_planner_sees_it |
| 310 | anybody | Two daily jobs at once, or one while a planner changes, stops or switches on | Each visit once, and nobody's change is lost | `tools/repeat_two_jobs.py` in two transactions |
| 311 | manager | One series cannot be made | The others are; the series says why and is tried again the next day | unit test_one_that_goes_wrong_stops_no_other |
| 312 | technician | Gets a series of thirteen visits | One message with the rhythm and the first days, in their language; none from the job | browser R02, unit test_one_message_for_a_series, test_in_the_language_of_the_worker |
| 313 | technician | Changes a series over RPC, or presses Can't do on one visit | Refused; that visit goes back to the planner, the series goes on | unit test_a_technician_reads_and_changes_nothing, test_the_technician_can_not_do_one |
| 314 | planner | In another company | Neither reads nor stops the series | unit test_companies |
| 315 | manager | Updates a database in use from 19.0.1.8.5, deletes the job, updates again, uninstalls, installs | The job comes once, stays deleted, is gone, is there again; no order or message is made | by hand on 27 December 2026; `tools/update_after.py` for the deleted job |
| 316 | manager | Brings in recurrences from another system with their orders | No message and no visit at that moment; the job goes on after the last order | unit test_it_goes_on_after_the_last_one, test_an_old_one_that_ended; ✗ not run with data of a real one |
| 317 | manager | Has OCA `fieldservice_recurring` as well | Both keep working | by hand on 27 December 2026: both test suites in one database |
| 318 | planner | Fills in a series on 390 px | Nothing sticks out | browser R08 |

## Where the work is

| # | Who | What | Expected | Checked by |
|---|---|---|---|---|
| 23 | planner | New work order from a contact | An order at that address, the location is made once | unit test_new_work_order_from_a_contact |
| 24 | planner | From a contact with several sites | The contact's own site goes first | unit test_the_contacts_own_site_goes_before_one_it_owns |
| 25 | planner | From a contact without an address | The order opens and says there is no address | browser P09, unit test_no_address |
| 140 | planner | Picks an existing customer without a location on a new order | The order is at that customer; the location is made when it is saved, no second customer | browser P14, unit test_a_customer_without_a_location, test_a_person_at_a_company_without_a_location |
| 141 | planner | Picks a customer with one location, or with several | The one is filled in; of several the planner chooses | browser P14, unit test_the_only_location, test_of_several_the_planner_chooses |
| 142 | planner | Gives an order to another customer | The location follows; not under a signature | unit test_another_customer_on_an_order, test_not_under_a_signature |
| 174 | planner | Imports or adds a location at a customer with another name or address, also twice | A location of its own under the customer; the customer keeps its name, address and type | unit test_a_new_location_does_not_rename_the_customer, test_the_same_import_twice, test_a_location_at_a_tenant_of_another_owner |
| 175 | planner | Adds the customer itself as a location | The same contact, no second one | unit test_the_customer_itself_as_a_location |
| 176 | planner | Gives a location that is the customer itself another name | The location gets a contact of its own with that name; the customer keeps its name | unit test_another_name_for_a_location_that_is_the_customer, test_an_import_renames_a_location_that_is_the_customer |
| 177 | planner | Changes only the address of such a location | The customer's address: it is one place | unit test_the_same_name_or_another_address |
| 26 | technician | Opens an order without address or phone | No dead links | browser E17 |
| 27 | planner | A wrong address | Looked up when somebody opens the map; what is not found is said on the order, the location and the map, and has a filter | browser M09, unit test_not_found_is_said_and_not_asked_again; more in 368 to 376 |
| 28 | planner | Create work order on a helpdesk ticket | Title and description come along, the order names the ticket and the ticket gets a message with the order | browser P10, unit test_seam |
| 145 | planner | Presses Create work order on a ticket | The order at the ticket's customer, with its subject and description; Work orders on the ticket and From ticket on the order | browser P10, unit test_from_the_ticket_and_back |
| 146 | helpdesk agent | Without a right in Field Service, opens a ticket | No button and no orders | unit test_who_sees_the_buttons |
| 178 | two planners | Press Create work order on one ticket: a double click, two tabs, together | One order, both see it | unit test_pressed_twice, browser P17 |
| 179 | planner | Presses it again on a ticket that shows its order | A second one | unit test_pressed_twice, browser P17 |
| 180 | planner, AI | Uses the Actions menu or the method again | The order that is still open; a new one when all are closed | unit test_again_without_a_screen |
| 181 | planner | From a ticket of a delivery address, or with a location on it | The order is there, not at the head office | unit test_where_the_ticket_is_about |
| 183 | agent | Merges a ticket that has a work order into another (Helpdesk Pro) | The ticket that goes on has the order | unit test_a_merged_ticket, with `pan_helpdesk` next to it |
| 184 | helpdesk agent, AI | Without a right in Field Service, reads a ticket with all its fields | The ticket, without its orders; no access error | unit test_who_has_no_field_service |
| 29 | planner | The order belongs to a project | Hours go on that project | unit test_time_goes_to_the_project_of_the_order |
| 30 | seller | Sells a product that makes a work order | OCA `fieldservice_sale` makes it. The sales order bills the work, Create invoice here only the materials. The work order has the customer, the address and the product as its subject | unit test_sold_done_and_billed_once, test_the_sales_order_bills_first, test_one_order_for_the_whole_sale, test_sold_at_a_fixed_price; browser 475 |
| 473 | seller | Sells that to a customer without a service location, or has no Field Service rights | OCA stops: "FSM Location must be set", or no access to the template. A seller needs Field Service / User, and picks the Service Location on the quotation | ✗ OCA's, tried by hand in the shell |
| 474 | planner | New Quotation on a work order, twice quickly | One quotation for that customer and address; Quotations on the order opens it, Work Order in its Actions menu goes back. It does not bill this work | browser 474, unit test_a_quotation_for_extra_work, test_pressed_twice, test_it_does_not_bill_this_work |
| 475 | technician | The same without rights in Sales, or without Sales | No button | unit test_who, test_without_sales |
| 476 | manager | Reporting, Work Orders Analysis: pivot, graph, list | Number, planned and worked hours, on time or late, hours and materials invoiced or to invoice, per worker, type, customer, stage, month. A row opens the work order. With 20,000 orders: seconds | browser 476 (LOAD=20000), unit test_report.py |
| 477 | technician, planner, manager of another company | Looks for that report | Not there, and nothing to read over RPC | browser 477, unit test_who, test_another_company |
| 478 | technician with Sales | New Quotation on the phone | The quotation opens; back on the work order there is one | browser 478 |

## The map

The browser scenarios give the pictures of the map and the answers of the service themselves:
nothing goes to OpenStreetMap or Google. ✗ The real services were not asked.

| # | Who | What | Expected | Checked by |
|---|---|---|---|---|
| 360 | technician | Opens the map in My work today on a phone | Their stops numbered by time, a line between them, the list below; a stop without a place is in the list | browser M01, unit test_by_time_with_place_and_workers |
| 361 | technician | Taps a pin, Navigate, Open, and the back button of the phone | The stop opens in the list; back on the same map with the same stop | browser M02 |
| 362 | technician | Pulls the list up; has more stops than Google Maps takes on a phone | The list is higher; a second route that starts where the first ends | browser M03 |
| 363 | planner | Opens Map, folds a worker, groups by stage | A colour and numbers per worker, today only; folded pins are gone; grouped by stage there are no lines | browser M04 |
| 364 | planner | Two orders at one address | Two pins side by side, each opens its own order | browser M05 |
| 365 | planner | Moves a pin, or presses Discard | The place is saved, Navigate goes there; Discard changes nothing | browser M06, unit test_move_a_pin |
| 366 | technician | Tries to move a pin | No button, and the server refuses | browser M02, unit test_move_a_pin |
| 367 | planner | A customer whose name is HTML | Shown as text | browser M07 |
| 368 | anyone | The server with the pictures cannot be reached, or is switched off | No map background; pins, lines and list are there | browser M08 |
| 369 | planner | An address that was never looked up | On the map without a reload, one address each second | browser M09 |
| 370 | manager | Nobody opens a map | No address and no picture is asked | browser M01, unit test_nothing_goes_out_before_somebody_opens_a_map |
| 371 | manager | Sets Never, or With every work order | No address leaves; or it is looked up before anybody opens the map | unit test_never, test_with_every_work_order |
| 372 | planner | Corrects an address that was not found | Looked up again, once | browser M09, unit test_not_found_is_said_and_not_asked_again |
| 373 | planner | Typed or moved the place, then changes another field or the address | It stays; with another address it is looked up again | unit test_what_somebody_typed_stays, test_coordinates_that_were_there_stay |
| 374 | manager | The service is down, or answers with nonsense | Saving goes on, nothing is called not found, tried again in an hour | unit test_the_service_is_down, test_trouble_is_not_an_address_that_is_not_there |
| 375 | planner | Changes an address while it is looked up | The answer for the old one is thrown away | unit test_changed_while_the_service_was_thinking |
| 376 | manager | Uses a Nominatim or a map server of their own | Asked there; an address without {z}, {x} and {y} is refused | unit test_a_server_of_your_own, test_settings |
| 377 | technician | Opens a map with orders of others or of another company | Only their own | unit test_a_technician_has_their_own_work_only, test_another_company, test_who_has_no_field_service |
| 378 | planner | 500 orders on one day | On the screen within 8 seconds; above 1000 the map says how many it shows | browser M10, unit test_many_orders_take_few_queries, test_not_more_than_it_can_show |
| 379 | manager | Updates from 1.8.5 with places typed in; uninstalls while an own action uses the map | The places stay and nothing is looked up; the action goes on without the map | by hand |

## The technician's day (phone, 390 px)

| # | Who | What | Expected | Checked by |
|---|---|---|---|---|
| 31 | technician | Signs in | My work today, with time, customer and address | browser E01, unit test_own_orders_of_today_only |
| 32 | technician | A whole job: start, note, material, photo, signature, finish | Done, one report, back on the list with the next job | browser E02 |
| 33 | technician | Taps Start twice quickly | One start, no error | browser E03 |
| 34 | technician | Taps Finish four times on a slow network | One report | browser E07 |
| 35 | technician | Presses Stop without a network | Told that the connection is lost; Stop works after it is back | browser E06 |
| 36 | technician | Works a whole job without a network | Everything is kept until it is back | 390 and after, on the page Work offline |
| 37 | technician | Refreshes with a half typed note | The note is kept | browser E13 |
| 38 | technician | Finishes in one tab and again in another | A message that it is closed, one report | browser E04, unit test_cannot_finish_twice |
| 39 | technician | Types a note in an old tab after the customer signed and the order is Done | Refused, what was signed stays | browser E05, unit test_what_is_signed_stays, test_every_field_of_a_done_order |
| 40 | technician | Opens the link in a message on the phone | The phone screen, not the office form | browser E18 |
| 41 | technician | Long subject and long request | Nothing sticks out | browser E16 |
| 42 | technician | Starts a second order while the first runs | Told which one to stop | unit test_one_order_at_a_time, test_two_starts_at_the_same_moment |
| 43 | technician | Starts, breaks for lunch, starts again | The break does not count | unit test_a_break_does_not_count |
| 44 | technician | Stops an order that was not started | A sentence | unit test_refusals |
| 45 | technician | Finds late and future orders | All my work | unit test_all_my_work_is_every_open_order |
| 46 | technician | Did not finish yesterday | Still on My work today | unit test_started_and_not_finished_stays |
| 163 | technician, colleague | A part is missing; a colleague comes back four days later | The time of both visits; the report starts at the first visit | unit test_the_report_starts_at_the_first_visit |
| 143 | technician | Has work without a planned time | On My work today, after the planned work, under Not planned | browser E24, unit test_work_without_a_time_comes_last |
| 148 | technician | Opens Field Service | My work today. Only their own work in the menu, no second icon | browser E25, unit test_a_technician_comes_to_their_own_work, test_a_menu_of_another_module_is_not_the_technicians |
| 151 | technician | Presses Start or Stop, it arrives and the answer gets lost; presses again | One Start, one Stop, and the screen shows the button of now | browser E26, unit test_start_again, test_stop_again |
| 152 | technician | Saves a material and a photo, the answer gets lost; saves again | Each there once, also on the invoice; what was changed in between counts | browser E27, unit test_sent_again_is_there_once, test_two_of_the_same_product, test_sent_again_at_the_same_moment |
| 153 | technician | Lets the customer sign and presses Finish, the answer gets lost; presses again | Done, signed at the first moment, nobody signs twice; another text is still refused | browser E27, unit test_the_signature_sent_again, test_something_else_is_still_refused |
| 154 | technician | Finish arrives and the answer gets lost; presses again | Told it is closed, back on the list, one report | browser E27, unit test_cannot_finish_twice |
| 155 | technician | Types a note, then opens the camera, and the phone closes the browser | The note was saved before the camera opened; the photo itself is taken again | browser E28 |
| 156 | technician | Types a note without a network and saves when it is back | The note waited on the screen | browser E28; half a minute without a network by hand |
| 157 | technician | Adds a photo without a network | The dialog does not open, the rest waits on the screen | browser E28; on the page Work offline the photo waits too: 390 |
| 158 | technician | Is signed out halfway and presses Stop | Told that the session expired; the note is kept | by hand in the browser |
| 149 | planner, manager | Opens Field Service, also with the Technician right | The overview; My work today under Operations | browser P16, unit test_the_office_comes_to_its_overview |
| 47 | technician | 1000 orders behind them | My work today within 8 seconds from the sign in page | browser L05 |

## Without a network (`pan_field_service_offline`)

| # | Who | Does | Expected | Checked by |
|---|---|---|---|---|
| 390 | technician | Closes the browser, opens it again without a network and does a whole job: clock, notes, materials, photo, worksheet, two signatures, Finish; the browser is closed halfway once more | All of it is there, and on the order once when the network is back; nothing of it is left on the phone | browser O390, unit test_a_whole_job |
| 391 | technician | Every answer of the server gets lost once | Exactly once on the order | browser O391, unit test_all_of_it_twice_is_once |
| 392 | technician | The planner gave the order to somebody else meanwhile | Not taken over: they read it, copy it, and discard it after a question; other orders go on | browser O392, unit test_taken_from_me_meanwhile |
| 393 | technician | The office wrote What was done meanwhile | Both are shown: Use mine or Keep this one; nothing is overwritten before that | browser O393, unit test_notes_of_somebody_else, test_changed_again_after_they_chose |
| 394 | technician | The customer signed, and the office changed the request, materials, photos or worksheets before that came in | The signature is not taken over and it says what changed; the customer signs again | browser O394, unit test_a_signature_covers_what_they_saw |
| 395 | two technicians | One logs out with changes that wait, the other logs in on the same phone | Never see or send each other's work; it is sent when the first logs in again | browser O395, unit test_of_another_user, test_whose_phone_it_is |
| 396 | technician | The session expired while they were without a network | The work stays on the screen, it asks to log in, and is sent after that | browser O396 |
| 397 | technician | Has the page open in two tabs | Both show the same, one of them sends | browser O397 |
| 398 | technician | Starts on two phones without a network | One clock; the second hears of it | browser O398, unit test_two_phones_of_one_person |
| 399 | technician | Finishes without a signature, signs with an open question or a number that is none, Can't do without a reason | The same questions as with a network | browser O399, unit test_without_a_signature_and_not_done |
| 400 | manager | Updates the module while a phone has changes that wait | The new page comes, what waits stays and is sent | browser O400 |
| 401 | technician | Only opened My work today, and then has no network | The page and the work were taken along; Open the full order goes back | browser O401 |
| 402 | technician | Dutch, and a laptop | Dutch also at the first visit and without a network; 1.500 asks which number | browser O402 |
| 403 | technician | Forgot the clock and presses Stop a day later without a network | Asks when they stopped, not before the start | browser O403, unit test_forgotten, test_when_somebody_stopped_cannot_be_anything |
| 404 | technician | Puts the phone away before the network is back | Sent in the background where the browser can (Chrome on Android) | browser O404, the sync event given by hand |
| 405 | technician | The server has a problem with one thing | After three times that order waits, the others go on; Try again | browser O405 |
| 406 | technician | Presses come in late, or the clock of the phone is wrong | The hours are of when it was pressed; not in the future, not before Start, not over hours on another order, not older than 30 days | unit test_moment.py |
| 518 | technician | Taps Start, Stop or Finish twice | It counts once, and the second tap opens nothing else | browser E30, O406 |
| 519 | technician | Changes a number of a material and types on in the notes | Every letter is there | browser E29 |
| 520 | technician | One order asks which text stays, another was refused | Once the first is answered the other is tried again | browser O407 |
| 521 | technician | Finishes an order after the page was drawn again while it opened | It finishes; it could hang before | browser E02 on an updated database |
| 407 | technician | Start on the phone without a network at 8, a colleague from 10 to 11, the first comes in at 12 | The start is 8, the end 11, the hours are added up | unit test_the_first_start_and_the_last_stop |
| 408 | somebody who tries | Sends another order, another user, another moment, a wrong type, a script as photo, 13 MB, a form from another site | Refused, nothing changed, and no word about orders of others | unit test_no_sense, test_somebody_elses_order, test_no_photo, test_too_large, test_not_from_another_site, test_nobody_chooses_a_moment_from_outside |
| 409 | employee without orders, portal | Opens the page | No data | unit test_who_does_not_work_on_orders, test_an_employee_who_does_not_work_on_orders |
| 410 | technician | Uses it on a real iPhone or Android phone, from the home screen | Opens cold and sends | ✗ not run: no phone here |
| 411 | manager | Updates, and uninstalls with things taken over | The orders and hours stay | by hand |

## Clocks

| # | Who | What | Expected | Checked by |
|---|---|---|---|---|
| 48 | technician | Forgot Stop, presses it the next morning | Asked when they stopped; only that time counts | browser E09, unit test_it_asks_when_the_work_ended, test_twelve_hours_of_one_day |
| 264 | technician | Presses Stop on a day that was approved meanwhile in Open Timesheets | It stops; the hours go to the nearest open day, or only on the order, and a note says so | by hand with both installed: unit test_the_hours_go_to_the_nearest_open_day, test_everything_is_approved |
| 49 | technician | Same, with an empty time, one before the start or in the future | Refused | browser E09, unit test_it_asks_when_the_work_ended |
| 50 | technician | Same, and Esc | The clock still runs | browser E09 |
| 51 | technician | Forgot Stop, and the customer wants to sign, or presses Finish without signature | Asked first when they stopped, then signed or finished | browser E22, unit test_finish_asks_too |
| 52 | planner | Completes an order with a clock that ran a week | No time added, a note to fill it in | unit test_closed_by_the_office_it_bills_no_week |
| 53 | technician | Works 11 hours, or 22:00 to 03:00 | Not asked; the line is on the day they started | unit test_a_long_day_and_an_evening_are_not_asked |
| 164 | technician | Starts at ten past eleven at night, the customer signs at a quarter past one | Still on My work today after midnight; 2:05 hours on the day they started, signed on the next | by hand in the shell |
| 165 | technician | Answers When did you stop, the answer gets lost; answers again | The hours count once | by hand in the shell |
| 54 | technician | Works in the night the clock goes back | The hours really worked | unit test_the_night_the_clock_goes_back |
| 55 | technician | In another time zone than the server | Today is their today | unit test_own_orders_of_today_only |
| 56 | two technicians | On one order together | Each their own clock and timesheet line | browser E15, unit test_each_their_own_clock |
| 57 | technician | Presses Stop while only a colleague works | Refused, the colleague goes on | unit test_nobody_stops_a_colleague |
| 58 | technician | Lets the customer sign, or finishes, while a colleague's clock runs | Both stop, both count, the colleague gets a message | unit test_signing_stops_everybody, test_finish_stops_everybody |
| 59 | technician | Has no employee, with timesheets on | Told at Start, not at Stop | unit test_start_without_an_employee_says_why |
| 60 | manager | Unlinks the employee while they work | Stop works, a note says there is no line | unit test_employee_unlinked_while_working_does_not_block_stop |
| 61 | technician | Writes hours or a clock through the API | Refused | unit test_technician_cannot_write_the_time, test_a_clock_is_set_by_start_and_stop_only |
| 119 | technician | Leaves the company while their clock runs | The clock stops when the user is archived or deleted | unit test_the_clock_of_a_deleted_user, test_the_update_stops_a_clock_of_nobody |

## The office changes it while they work

| # | Who | What | Expected | Checked by |
|---|---|---|---|---|
| 62 | planner | Cancels it | The clock stops, the technician gets a message; Stop says it was closed | browser E08, unit test_who_loses_the_order_hears_it |
| 63 | planner | Gives it to somebody else | The clock stops, the time stays with who worked, both get a message | browser P05, unit test_an_order_given_to_somebody_else_stops_the_clock |
| 64 | planner | Takes one of two workers off | Only that clock stops | unit test_one_is_taken_off |
| 65 | technician | Saves notes on an order cancelled meanwhile | Kept | unit test_notes_after_a_cancel_are_kept |
| 168 | technician | Saves notes on an order that was given to somebody else meanwhile | ✗ Odoo's own access error; the text stays on the screen to copy | by hand in the browser |
| 169 | planner | Saves the subject while the technician saves notes | Both are kept | by hand in the browser |
| 170 | planner | Gives a signed order to a colleague, who finishes it | Finished | by hand in the shell |
| 66 | planner | Completes it | The clock stops | unit test_oca_complete_stops_the_clock |

## Sign-off and report

| # | Who | What | Expected | Checked by |
|---|---|---|---|---|
| 67 | technician | Finish without a signature or name | Told what is missing | browser E10, unit test_finish_needs_signature_and_name |
| 68 | technician | Nobody home | Finish without signature asks why; the report shows it | browser E10, unit test_say_why |
| 69 | customer | Signs at nine, the technician finishes at eleven | Signed at nine, for the time until nine | unit test_signed_at_the_moment_of_signing, test_signing_stops_everybody |
| 70 | customer | Gets the report by mail | One mail with notes, time, photos, materials and signature | unit test_finish_closes_and_mails_the_report, test_report_holds_the_work, test_on_the_report |
| 71 | customer | Has no email address | The order says nothing was sent | unit test_customer_without_email_is_told |
| 72 | technician | Many photos | All on the report | unit test_report_shows_every_photo |
| 73 | technician | A file that is no picture, or an empty one | Refused with a sentence, the order goes on | browser E11, unit test_a_broken_photo |
| 74 | technician | A photo of 100 MB | Refused | ✗ Odoo's own upload limit (128 MB), not run |
| 75 | technician | Emoji, right to left text and HTML in name, note and subject | Shown as typed | browser E12, unit test_odd_names |
| 76 | technician | A form per kind of work | Worksheet templates | with `pan_field_service_worksheet`: Worksheets, below |
| 77 | customer | Sees or signs the order on the portal | Their own page, and a link by mail | The customer, below |
| 78 | manager | Looks at the PDF | Fits the page | ✗ tests render HTML; seen by hand here without its styles, the lab cannot fetch them |
| 113 | technician | Changes notes, photos, materials or the name after the signature, before Finish | Refused, for the office too, until the signature is removed | unit test_nobody_changes_it_under_the_signature |
| 114 | technician | Remove signature | One click, a note says who and when; then the customer signs again | browser E20, unit test_remove_the_signature_and_sign_again |
| 115 | technician | Reopens a signed order, by dragging or through the API | Refused; the board does not drag | unit test_a_technician_opens_no_signed_order_again, test_the_board_of_a_technician_is_to_look_at |
| 116 | planner | Corrects notes, time, signer, material or photos of a Done order | A note with the old and the new value | unit test_a_note_with_old_and_new |
| 117 | technician | Can't do the job | Can't do asks why; the order is New again with the planner, or goes on with a colleague who is on it, and says which | browser E21, unit test_back_to_the_planner, test_a_colleague_goes_on, test_only_who_is_on_it |
| 124 | customer | Signs while the clock runs | Sign stops every clock first and shows the time they sign for | browser E22, unit test_signing_stops_everybody |
| 125 | planner | Lets the customer sign on the office form | The same, the time is in the dialog | unit test_the_office_signs_for_the_time |
| 126 | technician | Replaces or deletes the file of the signature, a photo or the report | Refused; other files in the chatter come and go | browser E23, unit test_a_technician_leaves_them_alone, test_nothing_is_put_in_their_place, test_the_chatter_goes_on |
| 127 | planner | Replaces such a file on a Done order | A note says which | unit test_the_office_leaves_a_note |
| 160 | technician | Finishes while the PDF cannot be made | Done all the same; a note on the order says nothing was mailed | unit test_no_report_does_not_stop_finish |
| 161 | technician | Finishes with twelve photos | One PDF of three pages; Finish took 3.4 seconds | by hand in the browser |
| 162 | technician | Taps the button of Finish without signature twice, with a reason of 4000 characters | One report | by hand in the browser |
| 166 | technician | Finishes while the mail server is down | Done; the mail shows as failed on the order | by hand in the shell |
| 167 | technician | Says Can't do, the answer gets lost; says it again | ✗ the order is back with the planner, and the second time Odoo's own access error shows | by hand in the shell |

## The customer: portal, link and messages

| # | Who | What | Expected | Checked by |
|---|---|---|---|---|
| 430 | customer | Opens Work Orders on the portal | The planned, running, Done and cancelled orders of their company, with search, sort, filter and pages; in their own language, on a phone too | browser C1, unit test_who_sees_an_order, test_search_sort_and_pages, test_the_home_page |
| 431 | customer | Looks for an order without a worker or a time | Not there until it is planned | unit test_not_what_is_still_being_planned |
| 432 | customer | Opens an order before the work is done | When, who, where and the request; no notes, no internal instructions, no prices | browser C1, unit test_what_is_not_for_the_customer |
| 433 | customer | Opens an order that is Done | What is on the report, and the PDF | browser C2, unit test_what_is_not_for_the_customer |
| 434 | other customer | Opens, downloads or signs the order of somebody else by its number | Their own portal, nothing of the order | unit test_another_customer, test_another_company |
| 435 | visitor | Opens an order or its PDF without a link | Asked to sign in | unit test_a_visitor_without_a_link |
| 436 | portal user | Reads orders, photos or materials over RPC | Refused; the page needs no right on a model | unit test_no_right_on_the_models |
| 437 | colleague | Opens Work Orders on the portal | No more than they see in Odoo | unit test_a_colleague_sees_no_more_than_in_odoo |
| 438 | manager | Has OCA `fieldservice_portal` too | One entry on the portal, ours; theirs for who has no order in ours | unit test_ocas_portal_next_to_it, with their module installed by hand |
| 439 | technician | Finishes while nobody is home, and asks the customer to sign | Done, one mail with a link, sent to the address they saw | browser C2, unit test_finish_and_ask, test_finish_and_ask_without_an_address |
| 440 | planner | Asks to sign on the form of a Done order, twice | One mail; after a minute again, with the same link | browser C3, unit test_ask_once, test_when_not_to_ask |
| 441 | customer | Signs with the link | Signed as on the phone, and the signed report comes by mail | browser C2, unit test_sign_with_the_link, test_sign_when_signed_in |
| 442 | mail scanner | Opens the link | Nothing changes | unit test_opening_the_link_changes_nothing |
| 443 | customer | The office changes the report while they read it | Not signed: they read it again first | browser C3, unit test_changed_while_they_read |
| 444 | two customers | Sign at the same time | The first one counts, one report; the other reads that there is nothing to sign | unit test_signed_twice; six at once by hand |
| 445 | somebody | Has a wrong link, or one of a cancelled, deleted or moved order, or of a former customer | This link does not work any more | browser C4, unit test_a_wrong_token, test_the_link_ends |
| 446 | customer | Signs without a name, with a broken picture or a file that is none | Refused | unit test_what_is_no_signature, test_a_name_is_text |
| 447 | technician | Goes on with the work after asking | The link shows no report and signs nothing until it is Done | unit test_opened_again |
| 448 | anybody | Looks for the link in Odoo | Only the mail to who was asked has it | unit test_the_token_is_nobodys, test_the_link_is_in_the_mail_alone, test_a_copy_is_not_asked |
| 449 | technician | Presses On my way, twice | One message to the customer with name and time: a text message with Odoo's SMS installed, else a mail | browser C5, unit test_on_my_way, test_on_my_way_in_a_text |
| 450 | technician | On my way on a closed order, one of somebody else, or to a customer without phone and email | Says so, nothing is sent | unit test_not_on_my_way, test_nobody_to_tell |
| 451 | planner | Sends the appointment, moves it, cancels it | A mail each time the planner presses, with a calendar file of the same appointment | browser C6, unit test_the_office_sends_the_appointment, test_cancelled_a_moment_after_it_was_sent |
| 452 | manager | Turns on Mail appointments | Planned, moved and cancelled are mailed by themselves; another subject or worker is not | browser C7, unit test_by_itself, test_several_at_once |
| 453 | manager | Imports orders, or plans in the past | No mail | unit test_not_from_the_system_and_not_for_the_past |
| 454 | planner | Plans for a customer without email, or somebody deleted the template | Planned; the order says nothing was sent | unit test_the_plan_stands_without_a_mail |
| 455 | customer | Gets a message in summer or winter time, in Dutch | The time on the clock at the location, in their language | unit test_summer_time, test_the_contact_in_their_language |
| 456 | customer | A real text message or mail arrives | It arrives | ✗ the lab sends nothing; the queue is checked |

## From an online appointment (`pan_field_service_appointment`, with odoo-open-appointments)

| # | Who | What | Expected | Checked by |
|---|---|---|---|---|
| 480 | manager | Turns on Create Work Orders on an appointment type, with an order type, team or template | Every booking of that type from now on makes a work order with them; without the switch nothing | browser A01, unit test_type_team_and_template, test_only_with_the_switch |
| 481 | customer | Books online and answers the questions | One work order: subject, customer, location, planned start and end, the colleague as worker, the answers in the description | browser A02, unit test_a_booking_makes_one_order, test_answers_in_the_description |
| 482 | customer | Books without an address | The order is there, with a location without a street and the warning that there is no address | browser A02, unit test_a_customer_without_an_address |
| 483 | customer | Books somebody who is no worker | An order without a worker, for the planner | unit test_a_colleague_who_is_no_worker |
| 484 | office | Confirms a request, two at once | No order until then, one after it | unit test_a_request_waits, test_confirmed_twice |
| 485 | customer | Moves or cancels with the link | The order moves or is cancelled with it; one mail | browser A06, unit test_moved_by_the_customer, test_cancelled |
| 486 | office | Gives the appointment to a colleague, or to another customer | The order follows; a worker the planner chose stays | unit test_moved_to_a_colleague, test_a_worker_the_office_chose_stays, test_another_customer |
| 487 | customer | Moves or cancels when the order was started, signed or closed | The order stays, the planner gets an activity | unit test_started_is_for_the_office, test_signed_is_for_the_office |
| 488 | office | Books a cancelled appointment again | The same order comes back | unit test_booked_again |
| 489 | planner | Moves the order, or gives it to another worker | The appointment moves too, and the customer gets its mail, once, also with Mail appointments on | browser A05, unit test_moved, test_moved_on_the_form, test_to_another_worker, test_the_customer_hears_it_once |
| 490 | planner | Moves the order over another appointment of that worker | Refused, nothing changes | unit test_on_another_appointment |
| 491 | planner | Takes the time off | The appointment stays, the order says that the customer still has one | unit test_without_a_time |
| 492 | planner | Cancels the order | The appointment is cancelled, one mail | unit test_cancelled |
| 493 | technician | Finishes before the time of the appointment | It is Attended: no reminder goes out | unit test_done_before_its_time |
| 494 | customer | Looks for a time when the worker is on a work order | Not free, also as one of several workers; the order of the appointment itself is not in the way | unit test_an_order_takes_its_time, test_as_one_of_the_workers, test_its_own_order_is_not_in_the_way |
| 495 | customer | Books while the planner plans the same worker | Never both unseen: who is second sees the other | unit test_the_office_plans_while_a_customer_books |
| 496 | planner, technician | Goes from the appointment to the order and back, also on a phone | A button on both, only for what they may see | browser A03, A04, unit test_who_may_what |
| 497 | planner | Makes the order of an appointment from before the switch, or when it could not be made | Create Work Order on the appointment, one also when two press | unit test_an_import_makes_nothing, test_made_by_hand_twice, test_a_booking_goes_on_when_the_order_cannot_be_made |
| 498 | manager | Imports appointments | No orders, no mails | unit test_an_import_makes_nothing, test_the_import_of_a_change |
| 499 | manager | Installs Field Service without Open Appointments, adds it later, uninstalls the module | Nothing, then it comes by itself; the orders and appointments stay | `tools/ci_test.sh` alone, appointment |

## Worksheets (`pan_field_service_worksheet`)

| # | Who | What | Expected | Checked by |
|---|---|---|---|---|
| 185 | manager | Makes a template with a number with limits and a choice | The list of questions shows what each asks | browser W01, unit test_made_on_the_form, test_what_a_question_needs |
| 186 | technician | Fills in a question of every type on the phone | One dialog, to draw the signature; a number gets the keyboard with numbers; out of range is marked while typing | browser W02, unit test_every_type |
| 187 | technician | A photo of 12 megapixels | Made smaller before it is sent | browser W02 |
| 188 | technician | With one hand on 390 wide | Nothing wider than the screen, nothing to tap lower than 40 px | browser W03 |
| 189 | technician | The phone closes the page while they type, or opens the camera | What was typed is saved | browser W04, W05 |
| 190 | technician | Types on while a slow save is on its way | Nothing jumps back, all of it is saved | browser W06 |
| 191 | technician | The answer of a save gets lost, or there is no connection for a while | Still on the screen, sent again, there once | browser W07, W08, unit test_an_answer_sent_again, test_the_same_again_under_the_signature |
| 192 | technician | Sign or Finish with a required question open | Told which ones, and they are marked; the clock goes on; no place to sign | browser W09, unit test_required_first, test_nothing_to_sign_on_before_that |
| 193 | technician | Answers 0, a comma, a point, or 2.1.5 | Zero is an answer, both are decimals, the last is marked and not saved | browser W02, W12, unit test_zero_is_an_answer |
| 194 | anybody | A value that does not fit the question, or a choice of another question | Refused by the server | unit test_what_does_not_fit_the_question |
| 195 | anybody | Changes a question on an order, or sends a worksheet with their own questions | Refused, or the template's all the same | unit test_the_questions_stay_as_they_are, test_what_is_sent_along_is_not_taken |
| 196 | technician | Adds a worksheet, twice by accident, and removes it | Once; gone. One of the office stays | browser W10, unit test_the_technician_adds_one_and_removes_it |
| 197 | planner | Gives an order a type, or another one | The worksheets of the type; one that was filled in stays | unit test_the_worksheets_of_its_type |
| 198 | planner | Puts a worksheet on the order and fills it in | The same questions on the office form | browser W13, unit test_the_office_adds_one_on_the_form |
| 199 | planner | Duplicates an order | The same worksheets, empty | unit test_the_next_visit_asks_the_same_again |
| 200 | anybody | Changes, adds, removes or replaces the file of a worksheet under the signature | Refused, for the office too | unit test_nobody_changes_it_under_the_signature, browser W09 |
| 201 | planner | Corrects an answer on a Done order | A note with the old and the new value | unit test_a_done_order_is_the_offices_to_correct |
| 202 | two technicians | Each their own question at the same moment | Both saved | browser W11, `tools/worksheet_two_people.py` in two transactions |
| 203 | two technicians | One lets the customer sign while the other saves an answer or adds a worksheet | It is there when they sign, or it is refused | `tools/worksheet_two_people.py` in two transactions |
| 204 | customer | Reads the report in their own language | Questions, answers, limits and dates in it; what was not answered is left out | unit test_what_the_customer_reads, test_in_the_language_of_the_customer |
| 205 | customer | Gets a report with five photos on a worksheet | Rows of three and two | unit test_photos_in_rows_of_three; the PDF by hand |
| 206 | manager | Changes or archives a template in use, or deletes it | What was filled in stays; deleting is refused | unit test_another_question_later_changes_nothing, test_in_use_it_is_archived_not_deleted |
| 207 | manager | Prints an empty worksheet | On paper to fill in | unit test_an_empty_one_on_paper; the PDF by hand |
| 208 | planner | Deletes two orders with worksheets | Gone, with their files | unit test_two_orders_deleted |
| 209 | technician, portal, employee | Reads or writes worksheets of others over RPC | Refused | unit test_a_technician, test_nothing_for_portal_and_a_plain_employee, test_a_technician_has_their_own |
| 210 | planner | In another company | Neither the templates nor the worksheets | unit test_companies |
| 211 | manager | Uninstalls with filled in and signed worksheets | The orders and their reports stay, nothing of the worksheets is left | `tools/worksheet_uninstall.py` |
| 212 | manager | Brings in worksheets from another system on done orders | With their own answers and moments, no notes of today | unit test_from_another_system_with_its_own_moments; ✗ not run with data of a real one |
| 214 | customer | Types their name while Sign is still on its way | The name stays | browser W09, unit test_sign_without_a_clock_reads_nothing_again |
| 215 | technician | Takes a photo that is none, or that the phone cannot read | The previous photo stays, the question says so, the rest is saved | browser X01 |
| 216 | technician | Types 1.8.5, 1.234,5 or abc over a measurement | Nothing is stored, it stays in the field, Save names the question, also after another answer | browser X02 |
| 217 | technician | Saves while the office removed the worksheet or gave the order another type | The rest is saved; they read what was not | browser X03, unit test_a_worksheet_that_was_removed |
| 218 | planner | Removes a worksheet with answers | A note with the answers | browser X03, unit test_a_worksheet_that_was_removed |
| 219 | two technicians | Fill in the same question | The second one reads who changed it and chooses; a note with the old and the new value | browser X04, X05, unit test_nothing_over_the_answer_of_another, test_ones_own_goes_on, `tools/worksheet_two_people.py` at one moment |
| 220 | technician | Fills in without a connection and reloads the page | Asked before it goes; put back after it, said, and saved; a lost photo is named | browser X06 |
| 221 | technician | The connection comes back | Saved by itself | browser W08 |
| 222 | technician | What was put back is older than the answer of somebody else, or the order is signed | Not over it; they read it | browser X07 |
| 223 | technician | A signature on a worksheet without a name | Counts as not answered, also when it is not required | browser X08, unit test_a_signature_without_a_name |
| 224 | planner | Corrects or empties an answer after signing | The report says that it was changed after signing, and when | unit test_changed_after_signing_is_on_the_report; the PDF by hand |
| 225 | technician | Presses Finish with a required question open and no signature | Told which questions, not to let the customer sign | unit test_required_first |
| 226 | technician | Presses Sign with required questions open | They are marked, and the first one comes on the screen | browser W09 |
| 227 | customer | Wants to read what they sign | Preview opens the report with what was typed | browser X10 |
| 228 | technician | Taps Discard next to Save | Both are 44 by 44 with space between; it asks first | browser X11 |
| 229 | technician | Add a worksheet at 390 wide | The round buttons are on the screen | browser X12 |
| 230 | manager | Gives a template its types | On the type as well; open orders nobody started or signed get it, and the manager reads how many | browser X13, unit test_planned_orders_get_it_too, test_from_the_template |
| 231 | manager | Takes a template off a type | Orders keep it | unit test_planned_orders_get_it_too |
| 232 | technician | Changes the type of an order over RPC | Refused; the worksheet of the office stays, and stays the office's | unit test_a_technician_does_not_change_the_type, test_what_the_type_asks_is_of_the_office |
| 233 | technician | Sends a WebP, in an answer or in Photos | A JPEG, so the report shows it | browser X14, unit test_a_photo_the_report_cannot_draw |
| 234 | customer | Signs while the office adds a worksheet or somebody changes an answer | The signature is not kept; the new questions are on the screen and marked, the name stays. The same when they press Sign | browser X09, X16, unit test_a_worksheet_added_while_they_sign, test_they_sign_for_what_is_on_the_screen |
| 235 | office user | Sends the context of an import over RPC | It switches nothing off | unit test_nobody_switches_a_check_off_from_outside |
| 236 | anybody | Puts an archived or empty template on an order over RPC | Refused | unit test_only_one_that_asks_something |
| 237 | planner | Copies an order and gives the copy another type | The worksheets of the new type, and the ones that were added by hand | unit test_a_copy_with_another_type |
| 238 | customer | Gets a report with pages of text in one answer, or a word without spaces | No line is cut, and it wraps | unit test_a_long_text_and_a_long_word; the PDF by hand |
| 239 | planner | Gives 500 orders another type | The worksheets go in one step: 0.7 s | by hand |
| 240 | customer | Signs, and the name is typed after the signature was saved | It is saved, with Save and with Finish; from then on it stays | browser S01, S02, unit test_the_name_after_the_signature |
| 241 | customer | Signs while the connection goes | The signature stays on the screen and is saved when the connection is back; closing the page asks first | browser S03, S05, unit test_signing_asks_the_server_nothing |
| 242 | technician | Presses Save, Sign or Finish without a connection, more than once | Each time a short message, not over Save | browser S04 |
| 243 | technician | Presses Sign or Finish with a choice between two answers open | The question comes on the screen; after the choice both go on | browser X04, X17 |
| 244 | technician | Types 1.500 in Dutch, or 1,500 in English | Asked which one it is; 1.5 and 1,5 are one and a half | browser X18 |
| 245 | technician | Taps the bin at a photo | Asked first; the other button is Replace Photo | browser X19 |
| 246 | technician | Leaves unsaved text on a shared phone | Gone when somebody else logs in, and after 7 days | browser X20 |
| 247 | technician | Closes the page while it is saving | What was saved is not kept on the phone, the rest is | browser X22 |
| 248 | technician | Goes to another screen while the phone reads a photo | Told to make it again, no error | browser X23 |
| 249 | technician | Saves an order that a colleague let the customer sign | Refused; the signed order is on the screen and what was filled in is named | browser X07 |
| 250 | manager | Changes the questions of a template | Orders where nobody did anything get them; the manager reads how many, and how many keep the old ones | unit test_other_questions_go_to_planned_orders, test_a_question_in_another_language |
| 251 | manager | Gives a question the same option twice | Refused | unit test_what_a_question_needs |
| 252 | office user | Imports templates after the orders | No order gets an empty worksheet or other questions | unit test_the_templates_after_the_orders |
| 253 | technician | Sends an SVG, a web page or half a photo over RPC | Refused, the photo stays | unit test_what_does_not_fit_the_question |
| 254 | planner | Replaces the photo of an answer on a Done order as a file | Refused; through the answer it is noted, and on the report | unit test_a_photo_past_the_answer |
| 255 | technician | Changes an answer on a cancelled order | Refused; the office can | unit test_a_cancelled_order |
| 256 | technician | Reads a question of one long word, or a long unit | It wraps; the office reads why a signed worksheet cannot be changed | browser X21 |
| 257 | manager | Puts a template of 20 questions on a type with 500 open orders, and changes a question | 4 s, and 2 s | by hand in the shell |
| 258 | customer | Signs when the connection is gone already, the order or a question | The pad opens, and it is saved when the connection is back; when it was never read, each tap says that there is no connection | browser S06, W16 |
| 259 | technician | Saves, finishes or leaves an order that a colleague let the customer sign, with a name or notes typed | Reads why; Keep leaves it, Discard changes shows the signed order | browser S07, S08, W17 |
| 260 | technician | Presses Sign on an order that was signed meanwhile | Refused, and the signed order is on the screen | browser W17 |
| 261 | technician | Types on after Save, and that save brings an answer of somebody else | Everything typed is there: the answer as Yours, the name, the notes and the other answers | browser W15 |
| 262 | technician | Lost a photo with the connection, and a colleague answered the question | Told to make it again | browser W18 |
| 263 | manager | Gives a template to another company, and changes a question | Orders of the first company keep the old questions | unit test_a_template_that_went_to_another_company |
| 500 | manager | Makes questions with Only when, in a template that was not saved yet | Yes, No, the options or Is filled in to choose from, only of questions before it; the list says Leak found?: Yes | browser B500, unit test_on_the_form |
| 501 | manager | Drags a question before the one it waits for | Red in the list, and refused at Save with both names | browser B501, unit test_what_a_condition_can_be |
| 502 | technician | Says Yes to Leak found?, fills in where, says No, and Yes again | Where and the photo come, go and come back with what was filled in; required and 1/2 count what is shown | browser B502, unit test_a_chain, test_what_is_hidden_is_not_required |
| 503 | technician | Has no number in a question that gets hidden, and lets the customer sign | It stops nobody, and is not on the report | browser B503, unit test_a_hidden_answer_is_kept_and_not_printed |
| 504 | planner | Fills in the worksheet at the desk | The same questions come and go | browser B504 |
| 505 | technician | The same without a network, with the page closed in between | As with one, and it is taken over by the server | browser O505, unit test_a_question_that_depends_on_another |
| 506 | manager | Removes, or changes the type or options of, a question that others wait for | Refused, with the name of the question to change first; all in one save can | unit test_the_question_it_points_at_changes, test_two_that_change_places_in_one_save |
| 507 | manager | Duplicates a template with conditions | They are about the questions of the copy | unit test_a_copy_points_at_its_own_questions |
| 508 | planner | Changes the answer on a Done order, and one that was hidden comes back | A note with it, and on the report Changed after signing | unit test_the_office_brings_an_answer_back |
| 509 | manager | Changes a condition while orders are planned, started and signed | Only the ones where nobody did anything ask the new questions | unit test_another_condition_goes_to_planned_orders, test_what_was_signed_before_stays_the_same |
| 510 | technician | Two of the same worksheet on one order | Each has its own answers and hidden questions | unit test_twice_on_one_order |
| 511 | somebody who tries | Changes a condition on an order over RPC | Refused | unit test_the_technician_changes_no_condition |
| 512 | manager | Prints an empty worksheet with conditions | Only when Leak found?: Yes under the question | unit test_on_paper |
| 513 | manager | Updates a database with worksheets that are planned, begun and signed | Everything is shown as before, the signed report is the same, and old questions can be waited for | by hand, from the version before; unit test_an_update_gives_the_old_ones_a_key |
| 514 | manager | Brings in worksheets with conditions from another system | Kept, also on a signed order | unit test_from_another_system; ✗ not run with data of a real one |
| 213 | technician | Fills in on a real iPhone or Android phone | As in the browser | ✗ Chromium with the size and touch of a phone only |

## Materials and stock

| # | Who | What | Expected | Checked by |
|---|---|---|---|---|
| 79 | technician | Adds a product on the phone | Quantity 1, no price asked | browser E02, unit test_whose |
| 80 | technician | Finishes, with Inventory | The stock goes down once, delivered to the customer | browser E02, unit test_out_of_stock_when_done |
| 81 | planner | Corrects the quantity after Done, also after a return or a change in Inventory | Only the difference leaves the stock or comes back; a delivery that still waits is lowered first | unit test_out_of_stock_when_done, test_returned_in_inventory, test_a_waiting_delivery_is_lowered, test_a_part_of_it_was_delivered |
| 82 | technician | Uses a product with serial numbers, and fills in none | A delivery waits for the office, a note says so | unit test_serial_numbers_wait_for_the_office |
| 83 | planner | Cancels or deletes an order with materials | What left the stock comes back, to where it came from | unit test_cancelled_takes_nothing, test_cancelled_or_deleted_it_comes_back, test_back_to_where_it_came_from |
| 84 | technician | Quantity zero, or less | Zero is taken along and not used: not on the report or the invoice. Less is refused | unit test_no_or_less_material |
| 85 | planner | Deletes material that left the stock | It comes back into stock first; refused when it is on an invoice | unit test_cancelled_or_deleted_it_comes_back, test_invoiced_it_stays |
| 86 | manager | Archives a product that was used | Still on the report and the invoice | unit test_an_archived_product_stays_on_the_order |
| 87 | technician | Without Inventory | Materials work, no delivery | unit test_out_of_stock_when_done (database alone) |
| 118 | technician | Uses a product with lots and one without | Only the one with lots waits | unit test_a_lot_does_not_hold_up_the_rest |
| 460 | technician | Products on the work order: searches, presses +, goes straight back | The catalog of what is sold, with what is in the van and no prices; the last press is on the order | browser 461, unit test_opens, test_add_and_take_off, test_no_prices_for_the_technician |
| 461 | technician | Presses + without a connection | Told it is not saved, the card shows what the order has, and pressing again counts | browser 462 |
| 462 | technician | The answer gets lost, presses again | Counted once | browser 463, unit test_sent_twice |
| 463 | technician | Presses in a screen of before, the office added some meanwhile | Nothing changes, the card shows the number of now and says so | browser 464, unit test_an_old_screen |
| 464 | technician | A catalog that was open when the customer signed, or on a closed order | Refused, and no button on the order | browser 467, unit test_not_under_a_signature, test_not_on_a_closed_order |
| 465 | technician | Scans serial numbers one after the other | Each on the next line, one piece each; those numbers leave the stock | browser 465, unit test_what_was_chosen_leaves, test_one_piece_per_serial |
| 466 | technician | A number the stock does not know, or none | Kept as typed; that one waits as a delivery for the office, the rest leaves | unit test_a_number_nobody_knows_waits |
| 467 | planner | Corrects a number or a quantity of a lot after Done | The wrong one comes back, the right one leaves | unit test_the_wrong_number, test_a_lot, test_filled_in_by_the_office |
| 468 | technician | Has a van (default warehouse of the user) | Numbers and stock of the van; what is only in another warehouse leaves there | unit test_from_the_van |
| 469 | office | Another price or a discount on a material | On the order and the invoice, also when the quantity changes later | browser 466, unit test_the_price_of_the_office |
| 470 | office | A customer with a pricelist, with Sales | Their price, also per quantity; without Sales the sales price | unit test_the_pricelist |
| 471 | office | A price with the tax in it, a customer who pays another tax | The price without that tax | unit test_with_the_tax_in_it |
| 472 | manager | Updates with materials on orders | Each has the price of its invoice, or else the sales price; no invoice changes | unit test_the_update |

## Hours to the timesheet and the invoice

| # | Who | What | Expected | Checked by |
|---|---|---|---|---|
| 88 | planner | Looks for what is not invoiced yet | Filter To invoice | browser P07, L04, unit test_with_the_hours_and_once |
| 89 | planner | Looks for Done orders where nobody pressed Start | Filter Done without time | browser P07 |
| 90 | office | Create invoice, twice quickly | One invoice, hours and materials | browser P08, unit test_not_before_done_and_not_twice |
| 91 | office | More hours or materials after the invoice | Only the rest is offered | unit test_extra_hours_after_reopening, test_with_the_hours_and_once |
| 92 | office | Credits or deletes the invoice | It is offered again | unit test_after_a_credit_note, test_credited_it_comes_back, test_deleted_invoice_line |
| 93 | office | A discount by credit note | Nothing comes back | unit test_a_discount_gives_no_hours_back |
| 94 | office | Hours on a sales order | Billed there, not here | unit test_the_sales_order_bills_them, test_every_hour_is_billed_once |
| 95 | office | Corrects the hours on the order or in Timesheets | The other follows | unit test_the_office_corrects_the_order, test_a_corrected_line_without_a_sales_order |
| 96 | office | No hourly rate yet | Asked for, once | unit test_no_price_asks_for_one |
| 97 | office | A customer with an invoice address | It goes there | unit test_goes_to_the_invoice_address |
| 98 | office | A customer who pays in another currency | The invoice in the currency of the company, changed on the draft | ✗ standard Odoo, not run |
| 129 | manager | Installs before there is a chart of accounts | The hours get the default sales tax when the chart comes, per company | unit test_a_chart_that_comes_later, test_each_company_its_own, test_at_install |
| 130 | office | The work or a material has no sales tax | Asked: Set the tax, or Invoice without tax | browser P13, unit test_asked_and_set, test_asked_and_meant, test_asked_who_may_not_change_products |
| 182 | office | A material without a price | On the draft invoice at 0, as on a sales order: it may be free | by hand in the shell |
| 131 | office | A customer abroad, work abroad | The tax of the fiscal position | unit test_a_customer_abroad |
| 132 | office | A customer abroad, work in our own country | Our own sales tax | unit test_work_at_home_for_a_customer_abroad |

## Rights and companies

| # | Who | What | Expected | Checked by |
|---|---|---|---|---|
| 99 | technician | Opens somebody else's order by its link | Refused | browser E14, unit test_technician_group_sees_own_orders_only |
| 100 | technician | Makes an order | Not allowed | unit test_technician_cannot_create_orders |
| 101 | technician | Stops or finishes somebody else's order through the dialog | Refused | unit test_the_dialog_is_for_ones_own_order |
| 102 | technician | Adds material to somebody else's order | Refused | unit test_whose |
| 103 | field service user | Changes an invoice line | Refused, reading works | unit test_a_field_service_user_changes_no_invoice |
| 104 | portal user | Reads orders, photos, materials or clocks | Refused | unit test_nothing_for_the_portal |
| 171 | portal user | Opens a work order by its link | Their own portal, nothing of the order | by hand in the browser |
| 172 | technician | Has work in two companies | On My work today of both, Start works | by hand in the shell |
| 105 | planner | Of another company | Sees nothing of it | unit test_another_company, test_other_company_photos_are_out_of_reach |
| 106 | planner | Two companies, each with stages and teams | Plan, start and finish work in both | unit test_plan_start_and_finish, test_a_company_with_its_own_stages |
| 107 | manager | Links a worker to a user | They see their orders | unit test_a_worker_with_a_user_sees_their_orders |
| 120 | technician | Finishes an order of a ticket they may not see | Finished | unit test_a_ticket_the_technician_may_not_see |
| 144 | bookkeeper | Invoices a Done order, without any right in Field Service | Invoicing, Customers, Work orders: only Done orders, to read and to invoice | browser P15, unit test_a_bookkeeper_invoices, test_a_bookkeeper_reads_done_orders_only, test_who_gets_nothing_more |
| 121 | planner | Links an invoice, or changes the contact of a worker | Takes a right in Invoicing, or a manager | unit test_the_link_to_an_invoice, test_the_contact_of_a_worker |
| 128 | technician | Changes the company, project, sales order or ticket of an order | Refused | unit test_whose_order_it_is |

## Install, update, remove

| # | Who | What | Expected | Checked by |
|---|---|---|---|---|
| 108 | manager | Installs over a Field Service in use | Its stages and teams stay | unit test_setup_over_stages_and_teams_in_use, `tools/ci_test.sh` update |
| 147 | manager | Has Field Service or Helpdesk, and installs the other; or has both and updates | The buttons between the two come by themselves; with one of the two nothing | `tools/ci_test.sh`; the update by hand |
| 109 | manager | Updates while somebody works | The clock goes on | unit test_the_update_keeps_a_running_clock |
| 110 | manager | Deletes the setup, then updates | Nothing comes back, nothing breaks | `tools/ci_test.sh` update |
| 133 | manager | Updates where the hours had no sales tax | The tax is set unless somebody took it off; the invoices without are named, none is changed | unit test_the_update_repairs_and_tells, test_the_update_leaves_what_was_set_by_hand |
| 111 | manager | Uninstalls | Hours and orders stay | unit test_uninstall_leaves_the_hours, test_uninstall_leaves_no_order_without_a_stage |
| 173 | manager | Updates from 1.8.0 with Done, signed and running orders; uninstalls; installs again | Nothing changed, Stop and Finish work; the five orders and their hours stay | by hand |
| 112 | manager | Works in Dutch | Dutch screens, buttons and errors, OCA's too | unit test_every_string_of_ours_has_dutch, test_every_string_of_the_bridge_has_dutch, test_our_mails_have_dutch_as_they_are_shipped, test_dutch_for_oca_still_fits, test_the_planners_form_is_dutch, test_what_oca_says_is_dutch_too |
| 134 | customer | Reads Dutch, the technician English, or the other way round | The report, the mail and the invoice line in the customer's language | unit test_the_customer_gets_their_own_language, test_the_report_is_the_customers, test_an_english_customer_of_a_dutch_technician, test_the_invoice_line_is_the_customers |
| 135 | customer | Has no language | That of the company | unit test_a_customer_without_a_language_gets_that_of_the_company |
| 136 | technician | Gets an order, or loses one, from a planner with another language | The message in their own language | unit test_the_technician_hears_it_in_their_own_language |
| 137 | planner | Reads why a technician with another language can't do the job | In their own language | unit test_the_planner_reads_why_it_was_not_done |
| 138 | manager | Updates with Dutch on and stages of their own name | Dutch comes in, their own names stay | unit test_a_name_somebody_gave_stays, test_our_stages_speak_dutch_after_installing |
| 139 | manager | Installs or updates, looks at the home screen | Field Service has our icon of now, also where an older one of ours was; one they chose or uploaded stays | unit test_menu_icon |
| 150 | manager | Updates where My Work was an app of its own | It is gone, the links to its screens work, a menu somebody added to it is under Operations | unit test_the_old_app_goes; the update by hand |
