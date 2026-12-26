# Worksheets

`pan_field_service_worksheet`: a company makes its own questions per kind of work, a
technician answers them on the phone, and they are on the customer's report.

| | Phone (390) | Desktop (1440) |
|---|---|---|
| Technician | ![](screenshots/phone-worksheet.png) | ![](screenshots/desktop-worksheet-technician.png) |
| Questions left | ![](screenshots/phone-worksheet-required.png) | |
| Office | | ![](screenshots/desktop-worksheet.png) |
| Template | ![](screenshots/phone-worksheet-template.png) | ![](screenshots/desktop-worksheet-template.png) |
| Report | ![](screenshots/phone-worksheet-report.png) | ![](screenshots/desktop-worksheet-report.png) |

The report as PDF:

![](screenshots/worksheet-report.png)

## Models

| Model | What |
|---|---|
| `pan.fsm.worksheet.template` | A template: name, sequence, company or everybody's |
| `pan.fsm.worksheet.question`, `.option` | Its questions, and what a Choice offers |
| `pan.fsm.worksheet` | A template on a work order |
| `pan.fsm.worksheet.answer`, `.choice` | A question as it was asked there, with its answer |
| `pan.fsm.worksheet.add` | The dialog of Add a worksheet |

## Decisions

- **A copy, not a link.** A worksheet copies its questions, in every language, the moment
  it is put on an order. Another template later changes nothing that was filled in or
  signed. A technician and the office change answers, never questions: only the server
  writes those.
- **Default per order type.** OCA's Type has Worksheets. An order gets those of its type;
  with another type the ones nobody touched are swapped. OCA's order templates set the
  type, so they bring the worksheets too. A field on the order template or the team
  would be a second place to look.
- **Yes or no** is two buttons, and No is an answer. A checkbox cannot tell "no" from
  "not looked at", and required would mean "yes".
- **Zero is an answer.** A number has `number_filled` next to it. Both a point and a comma
  are the decimal separator: the keyboard of a phone has one of them, not always that of
  the language. So 1,234 is one and a bit, never a thousand.
- **Out of range is allowed**, and marked while typing, in the office and on the report. A
  bad measurement is what the visit was for.
- **Required** stops Sign, a signature on the way in, Finish and Finish without
  signature, on the server, naming the questions. On the phone there is no place to sign
  until they are answered, so nobody signs for an incomplete worksheet. Sign does not
  read the order again there when no clock ran: that took away a name typed meanwhile. The office's
  Complete is not stopped: it is how an order is closed that nobody can finish.
- **One photo per question.** Two photos are two questions; photos in a row in the template
  are next to each other on the report, three wide. Other photos stay under Photos.
- **A signature on a worksheet** is a picture, a name and the moment the server saw it. To
  change the name, remove it and sign again. It locks nothing: the customer's signature
  on the order does.
- **What is signed stays**, as for notes and materials: nobody changes a worksheet, an
  answer or a file of one under a signature. After Finish the office corrects, with a
  note of the old and the new value.
- **Left out of the report**: a question without an answer, and a heading or worksheet with
  nothing under it. A customer does not have to read what does not apply.
- **Two people**: a save holds only the answers that changed. On the same question the last
  one wins. Signing and saving at one moment wait for each other: every save writes the
  row of the order, and Odoo does the second one again.
- **Who**: templates are made by the Field Service manager, as OCA's other configuration.
  A technician has the worksheets of their own orders, may add one, and may remove only
  what they added. Portal, public and a plain employee read nothing.
- **A copy of an order** asks the same again, empty, without archived templates.
- **A template in use** is archived, not deleted. A question can go: the answers stay.
- **Two of the same** on one order are numbered: Boiler check, Boiler check 2.
- **Uninstall** deletes the worksheets, the answers and their files. The reports that were
  sent stay on the orders.

What it does not do: questions that depend on an answer, a photo with a drawing on it, a
worksheet without a work order, a page for the customer to fill in.

## From Odoo Enterprise

By its database: a template there makes a model of its own, `x_project_task_worksheet_template_N`,
with a field per question.

| Theirs | Here |
|---|---|
| `worksheet.template`: `name`, `active`, `sequence` | the same on `pan.fsm.worksheet.template` |
| `worksheet.template`: `company_id` | `company_id`; empty is every company |
| `worksheet.template`: `model_id`, `res_model` | says which `x_` model to read; not kept |
| `worksheet.template`: `action_id`, `report_view_id` | not kept: screen and report are made from the questions |
| `project.project`: `allow_worksheets`, `worksheet_template_id` | the Worksheets of the order type that takes the place of the project |
| `project.task`: `worksheet_template_id` | `template_id` of a `pan.fsm.worksheet` on the order of that task |
| a field of `x_project_task_worksheet_template_N`, in `ir.model.fields` | a question: `field_description` is `name`, its order in the form view is `sequence`, `required` is `required` |
| a record of that model | a `pan.fsm.worksheet`; `x_project_task_id` gives the order |
| `x_name`, `x_project_task_id` | no question |

| Type of their field | Question | Value |
|---|---|---|
| `char` | `text` | `value_text` |
| `text`, `html` (such as `x_comments`) | `long_text` | `value_text`, html as plain text |
| `boolean` | `check` | `yes`, and `no` for false: there an empty box and no are the same |
| `integer`, `float`, `monetary` | `number` | `value_number` and `number_filled`: true unless the column is NULL; a 0 there may also be a question nobody answered |
| `date`, `datetime` | `date` | `value_date`; a time goes in a `text` |
| `selection` | `choice` | `choice_id`, one of the answer's own `choice_ids`; the options are in `ir.model.fields.selection` |
| `many2one` | `text` | `value_text`: the name of the record |
| `many2many`, `one2many` | `long_text` | `value_text`: the names, one per line |
| `binary` with the image widget | `photo` | `photo` |
| `binary` with the signature widget | `signature` | `signature`, `signature_name`, `signature_on` |
| `binary`, another file | none | an attachment on the order |

This table was made from what is publicly known of those tables. Check it on the
database at hand; it was not run against one.

### Import context

As superuser with `pan_worksheet_import=True` in the context (`test_import.py`):

- orders come in without the worksheets of their type;
- a worksheet takes its `name` and `answer_ids` as given, with questions, choices and
  `signature_on`, also on an order that is signed and done;
- without `answer_ids` it copies the template, as always;
- Sign and Finish do not ask for required answers.

For anybody who is not superuser the context does nothing. Values are still checked
against the type of their question. Give `choice_id` in a second write, when the choices
have an id.

## Files

| Path | What |
|---|---|
| `models/pan_fsm_worksheet_line.py` | What a question asks, of a template and on an order |
| `models/pan_fsm_worksheet_answer.py` | The answers: which value fits which type, and saving one |
| `models/fsm_order.py` | Worksheets of the type, required before signing, waiting for who signs |
| `static/src/worksheet_answers.js`, `worksheet_answer.js` | The screen, one field on the order |
| `report/work_order_report.xml` | On the customer's report |

`pan_field_service` has hooks for this and does nothing with them itself:
`_pan_signed_fields`, `_pan_signed_models`, `_pan_resent_fields`, `_pan_check_filled_in`.
