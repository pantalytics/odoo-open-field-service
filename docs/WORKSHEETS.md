# Worksheets

`pan_field_service_worksheet`: a company makes its own questions per kind of work, a
technician answers them on the phone, and they are on the customer's report.

| | Phone (390) | Desktop (1440) |
|---|---|---|
| Technician | ![](screenshots/phone-worksheet.png) | ![](screenshots/desktop-worksheet-technician.png) |
| Questions left | ![](screenshots/phone-worksheet-required.png) | |
| 1500 or 1,5 | ![](screenshots/phone-worksheet-which-number.png) | |
| Changed by somebody else | ![](screenshots/phone-worksheet-somebody-else.png) | |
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
  signed: see Other questions. A technician and the office change answers, never questions: only the server
  writes those.
- **Default per order type.** OCA's Type has Worksheets. An order gets those of its type;
  with another type the ones nobody touched are swapped. OCA's order templates set the
  type, so they bring the worksheets too. A field on the order template or the team
  would be a second place to look. The template shows the same types from its side.
- **Orders that are planned already** get a template that is added to their type too, when
  they are open and nobody started or signed. That goes for a template that gets its first
  question or comes out of the archive as well. Who does it reads how many orders. A
  template that is taken off a type stays on the orders that have it.
- **Other questions** in a template go to the worksheets where nobody did anything yet, on
  orders nobody started or signed. Where work was done the old questions stay. Who changes
  the template reads how many orders of each.
- **A technician does not change the type**: required questions would go with it.
- **Yes or no** is two buttons, and No is an answer. A checkbox cannot tell "no" from
  "not looked at", and required would mean "yes".
- **Zero is an answer.** A number has `number_filled` next to it. Both a point and a comma
  are the decimal separator: the keyboard of a phone has one of them, not always that of
  the language. 1.500 in Dutch, or 1,500 in English, can be both: it is refused with "is this
  1,5 or 1500?" until they type one of those.
- **Out of range is allowed**, and marked while typing, in the office and on the report. A
  bad measurement is what the visit was for.
- **A wrong number** ("1.8.5") stores nothing. It stays in the field in red and Save says
  which question it is; the answer that was there stays.
- **Required** stops Sign, a signature on the way in, Finish and Finish without
  signature, on the server, naming the questions. On the phone there is no place to sign
  until they are answered, so nobody signs for an incomplete worksheet. What is left is
  marked, and the first one comes on the screen. Sign does not
  read the order again there when no clock ran: that took away a name typed meanwhile. The office's
  Complete is not stopped: it is how an order is closed that nobody can finish.
- **The name** next to the customer's signature can be typed after it, as long as none was
  saved. Then it stays, like the signature.
- **One photo per question**, and Replace Photo says so. Two photos are two questions; photos in a row in the template
  are next to each other on the report, three wide. Other photos stay under Photos.
- **A photo is a JPEG or a PNG.** The phone makes every photo a JPEG of 1920 at most, and
  the server does so with what comes in another way: wkhtmltopdf draws no WebP. A file that
  is no photo, an SVG or half a photo changes nothing, over RPC too. The bin asks first. Photos on the order go the same way.
- **Preview** next to Sign opens the report as it is, for the customer to read.
- **A signature on a worksheet** is a picture, a name and the moment the server saw it. Without
  a name it counts as not answered, also when it is not required. To
  change the name, remove it and sign again. It locks nothing: the customer's signature
  on the order does.
- **What is signed stays**, as for notes and materials: nobody changes a worksheet, an
  answer or a file of one under a signature. After Finish the office corrects, with a
  note of the old and the new value. On the report such an answer says that it was changed
  after signing, and when.
- **They sign for what is on the screen.** The phone sends the version of every answer it
  shows. When the office added a worksheet meanwhile, or somebody else changed an answer,
  the signature is not kept and the rest is: the screen shows the news, and they sign again.
- **Left out of the report**: a question without an answer, and a heading or worksheet with
  nothing under it. A customer does not have to read what does not apply.
- **Only when.** A question can wait for an earlier question of its template: Yes or No, one or
  more options of a Choice, and for the other types that something is filled in. A chain
  works: when a question is hidden, what waits for it is hidden too. A heading can wait, but
  nothing can wait for a heading. One question to wait for and no and/or: who needs that makes two questions.
- **Hidden is not asked**: not on the screen, the report or the customer's page, not required,
  not in 3/5, and a wrong number in it stops nobody. The server decides that again at Sign and
  Finish, with the answers as they are then.
- **An answer that gets hidden is kept**, and is back when the question is. A slip of the thumb
  on No would otherwise throw away photos. The customer never sees it. When the office changes a Done order so
  that an answer comes back or goes, the note says so, and on the report the one that came back says that it was changed after
  signing.
- **What it points at has to stay.** A question cannot go before the one it waits for, and that
  one, its type or the chosen option cannot go: who saves reads which question to change first.
  Clearing the condition by itself would show a question nobody meant to ask. The template
  looks at the end of a save, so two questions can change places in one.
- **Conditions are copied** to the order with the questions, so another condition later follows
  Other questions, and what was signed stays as it was. They point at the `key` of a question or option
  and not at an id: a question that is not saved yet has one, and a copy of the template keeps
  them, so its conditions are about its own questions. An update gives the old ones a key.
- **When in doubt it is asked**: a condition that finds nothing before it, or data of an older
  version on a phone, shows the question.
- **On paper** nothing can be hidden: Print empty says Only when Leak found?: Yes.
- **Two people**: a save holds only the answers that changed, each with the version it
  started from. Nobody writes over what somebody else filled in without having read it: that
  one answer is not saved, the rest is, and the person sees who changed it, with their own
  text, Use mine and Keep this one. Sign and Finish wait for that choice. Replacing an answer of another person leaves a note with the old and
  the new value, also before Done. Over RPC a version is not required.
- **At one moment** signing and saving wait for each other: every save writes the
  row of the order, and Odoo does the second one again.
- **Signed meanwhile** by somebody else: the save is refused, the signed order comes on the
  screen, and what was filled in is named. With other things typed, such as the notes, they
  choose: Keep, to copy them first, or Discard changes, and then the signed order comes.
- **Typed while a save is on its way** stays, also when that save brings an answer of
  somebody else.
- **Signing without a connection**, the order or a question, works on an order that was
  opened with one: what the pad needs is read then.
- **Closed is the office's.** On a Done or cancelled order a technician changes no answer.
- **A worksheet that was removed** while somebody had it open does not stop their save: they
  read which answers were not saved. Removing one with answers leaves a note with them.
- **Without a connection** the answers wait on the screen, and are saved when it is back. What
  is not saved yet is also in the browser (`localStorage`), per order and user, until a save
  succeeds: after a reload it is put back, and the person reads that. Not over a newer answer
  of somebody else and not on what was signed. Photos and signatures are not kept there: the
  person reads which one to make again.
- **That text is not encrypted**, and is on the phone also when nobody is logged in. It is
  per database, user and order. It goes when it is saved. When Odoo opens, what the server
  has goes too, what is older than 7 days, and everything of another user of the same
  database: on a shared phone, text that somebody else never saved is lost then.
- **Who**: templates are made by the Field Service manager, as OCA's other configuration.
  A technician has the worksheets of their own orders, may add one, and may remove only
  what they added (`of_office` is not set). Portal, public and a plain employee read nothing.
- **A copy of an order** asks the same again, empty, without archived templates. A copy with
  another type asks what that type asks.
- **A template in use** is archived, not deleted. A question can go: the answers stay.
- **Two of the same** on one order are numbered: Boiler check, Boiler check 2.
- **Uninstall** deletes the worksheets, the answers and their files. The reports that were
  sent stay on the orders.

Known:

- With 60 questions or more on one order typing gets slow on an old phone.
- In the PDF a very long word in an answer goes a few pixels over the border.
- A photo or signature that was not saved when the page closed has to be made again.
- A new question comes after the last one with the default order number. In a template of more
  than 10 questions that were dragged it can come halfway: drag it.
- An answer to a question that was renamed or taken away while the order was open is not
  saved; the message names it, with the text.

What it does not do: a question that depends on two others at once, a photo with a drawing on it, a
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

### Questions that are not always shown

There Studio keeps that in the form view of the `x_` model: `ir.ui.view.arch_db`, the attribute
`invisible` of the field. It says when the field is hidden, `condition_values` when it is shown.
Write `key` = the name of the field on every question and answer, and `key` = the `value` of
`ir.model.fields.selection` on every option and choice. Then:

| `invisible` | `condition_key` | `condition_values` |
|---|---|---|
| `not x_leak`, `x_leak == False` | `x_leak` | `["yes"]` |
| `x_leak`, `x_leak == True` | `x_leak` | `["no"]` |
| `x_sort != 'gas'` | `x_sort` | `["gas"]` |
| `x_sort not in ['gas', 'water']` | `x_sort` | `["gas", "water"]` |
| `x_sort == 'gas'` | `x_sort` | every other option; there it also shows while nothing is chosen, here it does not |
| `not x_text`, `not x_date` | `x_text` | empty: is filled in |
| anything else, such as `and`, `or`, or a field further down | empty | empty: always shown, and name it in the log |

The same two on the answers of an order, also of a signed one. A field that is always `invisible`
is no question. A `required` with the opposite
condition of `invisible` is `required` here; another one is not, and goes in the log.

This table was made from what is publicly known of those tables. Check it on the
database at hand; it was not run against one.

### Import context

As superuser with `pan_worksheet_import=IMPORT` in the context, `IMPORT` from
`models/importing.py` (`test_import.py`):

- orders come in without the worksheets of their type;
- a worksheet takes its `name` and `answer_ids` as given, with questions, choices and
  `signature_on`, also on an order that is signed and done;
- without `answer_ids` it copies the template, as always;
- Sign and Finish do not ask for required answers;
- a template that is put on a type, or gets other questions, changes no order;
- no notes, and no moment at which an answer was filled in.

`IMPORT` is an object, so a context that comes in over RPC cannot hold it. For anybody who
is not superuser it does nothing. Values are still checked
against the type of their question. Give `choice_id` in a second write, when the choices
have an id.

## Files

| Path | What |
|---|---|
| `models/pan_fsm_worksheet_line.py` | What a question asks, of a template and on an order |
| `models/pan_fsm_worksheet_answer.py` | The answers: which value fits which type, and saving one |
| `models/pan_fsm_worksheet_condition.py` | Only when: the rule on the server, and what a template may have |
| `models/fsm_order.py` | Worksheets of the type, required before signing, waiting for who signs |
| `static/src/worksheet_answers.js`, `worksheet_answer.js` | The screen, one field on the order |
| `static/src/worksheet_keeper.js`, `unsaved.js` | What is not saved yet, on the screen and in the browser |
| `static/src/condition_field.js` | Only when, on the form of a template |
| `static/src/conditions.js`, and `static/src/shared/answers.js` in `pan_field_service` | The rule on the screen; the page for work without a network uses the second one too |
| `static/src/messages.js`, `reading.js` | What it says, and what a typed number means |
| `report/work_order_report.xml` | On the customer's report |

`pan_field_service` has hooks for this and does nothing with them itself:
`_pan_signed_fields`, `_pan_signed_models`, `_pan_resent_fields`, `_pan_check_filled_in`,
and on the phone form `PAN_BEFORE_BUTTON`: a widget can hold a button after the save.
