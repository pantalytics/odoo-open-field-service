# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from lxml import html

from odoo.addons.pan_field_service_worksheet.models.importing import IMPORT
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form

from .common import PNG, WorksheetCase


class TestCondition(WorksheetCase):
    """Leak found? Yes: where, how bad, and a photo when it is bad."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.leaks = cls.env["pan.fsm.worksheet.template"].create(
            {
                "name": "Leak check",
                "question_ids": [
                    (0, 0, {"sequence": number, "key": key, "name": name, **question})
                    for number, (key, name, question) in enumerate(
                        [
                            ("leak", "Leak found?", {"required": True}),
                            (
                                "where",
                                "Where is the leak?",
                                {
                                    "question_type": "text",
                                    "required": True,
                                    "condition_key": "leak",
                                    "condition_values": ["yes"],
                                },
                            ),
                            (
                                "bad",
                                "How bad?",
                                {
                                    "question_type": "choice",
                                    "option_ids": [
                                        (0, 0, {"key": k, "name": n})
                                        for k, n in (
                                            ("drop", "A drop"),
                                            ("wet", "Wet"),
                                            ("flood", "A flood"),
                                        )
                                    ],
                                    "condition_key": "where",
                                },
                            ),
                            (
                                "photo",
                                "Photo of the leak",
                                {
                                    "question_type": "photo",
                                    "required": True,
                                    "condition_key": "bad",
                                    "condition_values": ["wet", "flood"],
                                },
                            ),
                            ("rest", "Remarks", {"question_type": "text"}),
                        ]
                    )
                ],
            }
        )

    def setUp(self):
        super().setUp()
        self.job = self.order(person=self.tech)
        self.sheet = self.worksheet(self.job, self.leaks, user=self.tech_user)

    def says(self, sheet=None, **values):
        for key, value in values.items():
            answer = (sheet or self.sheet).answer_ids.filtered(
                lambda a, k=key: a.key == k
            )
            kind = answer.question_type
            if kind == "choice":
                value = answer.choice_ids.filtered(lambda c, v=value: c.key == v).id
            field = {"check": "value_check", "choice": "choice_id", "photo": "photo"}
            answer.write({field.get(kind, "value_text"): value})

    def shown(self, sheet=None):
        self.env.invalidate_all()
        return (sheet or self.sheet).shown_answer_ids.mapped("key")

    def question(self, key, template=None):
        return (template or self.leaks).question_ids.filtered(lambda q: q.key == key)

    def report(self, order=None):
        content, _kind = self.env["ir.actions.report"]._render_qweb_html(
            "pan_field_service.report_work_order", (order or self.job).ids
        )
        return " ".join(html.fromstring(content).text_content().split())

    # On a work order

    def test_a_chain(self):
        self.assertEqual(self.shown(), ["leak", "rest"])
        self.assertEqual(self.sheet.progress, "0/2")
        self.says(leak="yes")
        self.assertEqual(self.shown(), ["leak", "where", "rest"])
        self.says(where="   ")
        self.assertEqual(self.shown(), ["leak", "where", "rest"])
        self.says(where="Kitchen")
        self.assertEqual(self.shown(), ["leak", "where", "bad", "rest"])
        self.says(bad="drop")
        self.assertEqual(self.shown(), ["leak", "where", "bad", "rest"])
        for answer in ("wet", "flood"):
            self.says(bad=answer)
            self.assertEqual(self.shown(), ["leak", "where", "bad", "photo", "rest"])
        self.assertEqual(self.sheet.progress, "3/5")
        # The first one closes all of it, also what is still answered further on.
        self.says(leak="no")
        self.assertEqual(self.shown(), ["leak", "rest"])
        self.assertEqual(self.sheet.progress, "1/2")

    def test_what_is_hidden_is_not_required(self):
        mine = self.job.with_user(self.tech_user)
        with self.refused_with(UserError, r"Leak found\?$"):
            mine.pan_action_sign()
        self.assertTrue(self.job.pan_worksheet_missing)
        self.says(leak="yes")
        with self.refused_with(UserError, r"check: Where is the leak\?$"):
            self.sign(self.job)
        self.says(where="Kitchen", bad="wet")
        with self.refused_with(UserError, "Photo of the leak"):
            mine.pan_action_finish_unsigned()
        self.says(leak="no")
        self.env.invalidate_all()
        self.assertFalse(self.job.pan_worksheet_missing)
        self.sign(self.job).pan_action_finish()
        self.assertTrue(self.job.is_closed)

    def test_a_hidden_answer_is_kept_and_not_printed(self):
        self.says(leak="yes", where="Under the sink", bad="wet", photo=PNG)
        self.assertIn("Under the sink", self.report())
        self.says(leak="no")
        text = self.report()
        for words in ("Under the sink", "Where is the leak?", "Photo of the leak"):
            self.assertNotIn(words, text)
        self.assertIn("Leak found?", text)
        self.assertEqual(self.answer(self.sheet, "How bad?").answer, "Wet")
        self.says(leak="yes")
        self.assertIn("Under the sink", self.report())
        self.assertEqual(self.shown(), ["leak", "where", "bad", "photo", "rest"])

    def test_a_heading_and_every_other_type(self):
        kinds = {
            "number": {"value_number": 0},
            "date": {"value_date": "2027-01-01"},
            "photo": {"photo": PNG},
            "signature": {"signature": PNG, "signature_name": "Tom"},
            "long_text": {"value_text": "x"},
        }
        for kind, filled in kinds.items():
            with self.subTest(kind=kind):
                template = self.env["pan.fsm.worksheet.template"].create(
                    {
                        "name": kind,
                        "question_ids": [
                            (0, 0, {"key": "a", "name": "A", "question_type": kind}),
                            (
                                0,
                                0,
                                {
                                    "key": "b",
                                    "name": "B",
                                    "question_type": "heading",
                                    "condition_key": "a",
                                },
                            ),
                        ],
                    }
                )
                sheet = self.worksheet(self.job, template)
                self.assertEqual(self.shown(sheet), ["a"])
                sheet.answer_ids[0].write(filled)
                self.assertEqual(self.shown(sheet), ["a", "b"])

    def test_twice_on_one_order(self):
        """Each its own: the same questions, other answers."""
        other = self.worksheet(self.job, self.leaks)
        self.says(leak="yes")
        self.says(other, leak="no")
        self.assertEqual(self.shown(), ["leak", "where", "rest"])
        self.assertEqual(self.shown(other), ["leak", "rest"])
        shown = self.job.pan_worksheet_answer_ids._pan_shown()
        self.assertEqual(shown.mapped("key"), ["leak", "where", "rest", "leak", "rest"])

    def test_the_technician_changes_no_condition(self):
        answer = self.answer(self.sheet, "Where is the leak?")
        for user in (self.tech_user, self.planner):
            for vals in ({"condition_key": False}, {"key": "x"}):
                with self.assertRaises(AccessError):
                    answer.with_user(user).write(vals)

    # After signing

    def test_the_office_brings_an_answer_back(self):
        """The customer did not see it: the report says that it is from after that."""
        with self.at("2026-12-10 09:00:00"):
            self.says(leak="yes", where="Kitchen")
            self.says(leak="no")
        with self.at("2026-12-10 10:00:00"):
            self.sign(self.job).pan_action_finish()
        where = self.answer(self.sheet, "Where is the leak?")
        self.assertFalse(where._pan_is_corrected())
        with self.at("2026-12-11 10:00:00"):
            self.says(self.sheet.with_user(self.planner), leak="yes")
        self.assertTrue(where._pan_is_corrected())
        self.assertEqual(self.report().count("Changed after signing"), 2)
        notes = " ".join(self.job.message_ids.mapped("body"))
        self.assertRegex(notes, r"Where is the leak\?: nothing .* Kitchen")
        with self.at("2026-12-12 10:00:00"):
            self.says(self.sheet.with_user(self.planner), leak="no")
        notes = " ".join(self.job.message_ids.mapped("body"))
        self.assertRegex(notes, r"Where is the leak\?: Kitchen .* nothing")
        self.assertNotIn("Kitchen", self.report())

    def test_what_was_signed_before_stays_the_same(self):
        sheet = self.worksheet(self.job)
        self.fill(sheet)
        self.says(leak="no")
        self.sign(self.job)
        report = self.job._pan_portal_report()
        seen = self.job._pan_seen(report)
        self.leaks.question_ids = [
            (1, self.question("where").id, {"condition_values": ["no"]})
        ]
        self.question("rest").unlink()
        self.env.invalidate_all()
        self.assertEqual(self.job._pan_seen(self.job._pan_portal_report()), seen)
        self.assertEqual(self.shown(), ["leak", "rest"])

    # The template

    def test_what_a_condition_can_be(self):
        where, photo = self.question("where"), self.question("photo")
        other = self.template.question_ids[1]
        for question, vals, words in (
            (where, {"condition_key": "bad"}, "come after it"),
            (where, {"condition_key": "where"}, "come after it"),
            (where, {"condition_key": other.key}, "Choose again when Where"),
            (where, {"condition_key": "nothing"}, "Choose again when Where"),
            (where, {"condition_values": False}, "at which answers to Leak found"),
            (where, {"condition_values": ["maybe"]}, "at which answers to Leak"),
            (where, {"condition_values": ["yes", "maybe"]}, "Choose again"),
            (where, {"condition_values": "yes"}, "at which answers to Leak"),
            (where, {"condition_values": [["yes"]]}, "at which answers to Leak"),
            (where, {"condition_values": {"yes": 1}}, "at which answers to Leak"),
            (photo, {"condition_values": []}, "at which answers to How bad"),
            (photo, {"condition_key": "where"}, "Choose again when Photo"),
        ):
            for write in (
                lambda q=question, v=vals: q.write(v),
                lambda q=question, v=vals: self.leaks.write(
                    {"question_ids": [(1, q.id, v)]}
                ),
            ):
                with self.subTest(vals=vals), self.refused_with(ValidationError, words):
                    write()
        where.condition_values = ["no", "yes"]

    def test_the_question_it_points_at_changes(self):
        leak, bad = self.question("leak"), self.question("bad")
        for vals, words in (
            ([(1, leak.id, {"question_type": "text"})], "Choose again when Where"),
            ([(1, leak.id, {"question_type": "heading"})], "Choose again when Where"),
            ([(1, leak.id, {"sequence": 9})], "come after it"),
            ([(1, bad.id, {"question_type": "check"})], "at which answers to How bad"),
            ([(2, leak.id)], r"^Where is the leak\? is only shown at an answer to"),
            (
                [(1, bad.id, {"option_ids": [(2, o.id) for o in bad.option_ids[1:]]})],
                "at which answers to How bad",
            ),
            (
                [(1, bad.id, {"option_ids": [(2, bad.option_ids[1].id)]})],
                "Choose again when Photo",
            ),
        ):
            with self.subTest(vals=vals), self.refused_with(UserError, words):
                self.leaks.question_ids = vals
        for gone in (leak, bad.option_ids[1]):
            with self.assertRaises(UserError):
                gone.unlink()
        with self.refused_with(ValidationError, "Choose again when Where"):
            leak.template_id = self.template
        # Another name changes nothing.
        bad.option_ids[1].name = "Soaked"

    def test_two_that_change_places_in_one_save(self):
        """Halfway the save both are in the wrong place."""
        self.leaks.question_ids = [
            (1, self.question(key).id, {"sequence": number})
            for number, key in (
                (14, "rest"),
                (13, "photo"),
                (10, "leak"),
                (11, "where"),
            )
        ] + [(1, self.question("bad").id, {"sequence": 12})]
        self.leaks.question_ids = [
            (1, self.question("leak").id, {"question_type": "text"}),
            (1, self.question("where").id, {"condition_values": False}),
        ]
        # Gone, and what pointed at it is changed or gone too.
        self.leaks.question_ids = [
            (2, self.question("leak").id),
            (1, self.question("where").id, {"condition_key": False}),
        ]
        self.leaks.question_ids = [
            (2, self.question(key).id) for key in ("where", "bad", "photo")
        ]
        self.assertEqual(self.leaks.question_ids.mapped("key"), ["rest"])

    def test_a_copy_points_at_its_own_questions(self):
        new = self.leaks.copy()
        self.question("leak").name = "Something else"
        self.assertEqual(
            self.question("where", new)._pan_condition_text(),
            "Only when Leak found?: Yes",
        )
        sheet = self.worksheet(self.order(person=self.tech), new)
        self.says(sheet, leak="yes")
        self.assertEqual(self.shown(sheet), ["leak", "where", "rest"])
        self.assertEqual(len(self.leaks.question_ids), 5)

    def test_a_template_goes_with_its_questions(self):
        self.leaks.copy().unlink()

    def test_another_condition_goes_to_planned_orders(self):
        planned = self.worksheet(self.order(person=self.tech), self.leaks)
        self.says(leak="yes")
        self.leaks.question_ids = [
            (1, self.question("where").id, {"condition_values": ["no"]})
        ]
        self.says(planned, leak="no")
        self.assertEqual(self.shown(planned), ["leak", "where", "rest"])
        self.assertEqual(self.shown(), ["leak", "where", "rest"])

    def test_on_the_form(self):
        with Form(self.env["pan.fsm.worksheet.template"]) as form:
            form.name = "Pump"
            with form.question_ids.new() as question:
                question.name = "Noise"
                question.question_type = "choice"
                with question.option_ids.new() as option:
                    option.name = "Loud"
                    loud = option.key
                noise = question.key
            with form.question_ids.new() as question:
                question.name = "Since when"
                question.condition_key = noise
                # What the widget of condition_key does.
                question._values["condition_values"] = [loud]
                question._values._changed.add("condition_values")
        first, second = form.record.question_ids
        self.assertEqual((first.key, first.option_ids.key), (noise, loud))
        self.assertEqual(second._pan_condition_text(), "Only when Noise: Loud")

    def test_on_paper(self):
        content, _kind = self.env["ir.actions.report"]._render_qweb_html(
            "pan_field_service_worksheet.report_empty_worksheet", self.leaks.ids
        )
        text = " ".join(html.fromstring(content).text_content().split())
        self.assertIn("Only when Leak found?: Yes", text)
        self.assertIn("Only when Where is the leak?: filled in", text)
        self.assertIn("Only when How bad?: Wet, A flood", text)

    # What was there before

    def test_an_update_gives_the_old_ones_a_key(self):
        """Without keys, as before this version: what is planned can still get a condition
        on a question that was there."""
        leaks = self.env["pan.fsm.worksheet.template"].create(
            {
                "name": "Old",
                "question_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Sort",
                            "question_type": "choice",
                            "option_ids": [(0, 0, {"name": n}) for n in "AB"],
                        },
                    ),
                    (0, 0, {"name": "Which"}),
                ],
            }
        )
        planned = self.worksheet(self.order(person=self.tech), leaks)
        sort = planned.answer_ids[0]
        models = {
            name: self.env[f"pan.fsm.worksheet.{name}"]
            for name in ("question", "option", "answer", "choice")
        }
        self.env.flush_all()
        for name in ("question", "option"):
            table = models[name]._table
            self.env.cr.execute(f"ALTER TABLE {table} ALTER key DROP NOT NULL")
        for model in models.values():
            self.env.cr.execute(f"UPDATE {model._table} SET key = NULL")
        for model in models.values():
            model._init_column("key")
        self.env.invalidate_all()
        first, second = leaks.question_ids
        self.assertEqual(first.key, str(first.id))
        self.assertEqual(sort.key, first.key)
        self.assertEqual(sort.choice_ids.mapped("key"), first.option_ids.mapped("key"))
        self.assertEqual(self.shown(planned), planned.answer_ids.mapped("key"))
        leaks.question_ids = [
            (
                1,
                second.id,
                {
                    "condition_key": first.key,
                    "condition_values": [first.option_ids[1].key],
                },
            )
        ]
        self.assertEqual(planned.answer_ids[0], sort, "the same question stays")
        self.assertEqual(self.shown(planned), [first.key])
        sort.choice_id = sort.choice_ids[1]
        self.assertEqual(self.shown(planned), [first.key, second.key])

    def test_from_another_system(self):
        """As docs/WORKSHEETS.md tells it, with the names of its fields as keys."""
        order = self.sign(self.job_without_questions()).sudo()
        order.pan_action_finish()
        Sheet = self.env["pan.fsm.worksheet"].sudo()
        sheet = Sheet.with_context(pan_worksheet_import=IMPORT).create(
            {
                "order_id": order.id,
                "template_id": self.leaks.id,
                "name": "Leak check",
                "answer_ids": [
                    (
                        0,
                        0,
                        {
                            "key": "x_leak",
                            "name": "Leak",
                            "question_type": "check",
                            "value_check": "no",
                        },
                    ),
                    (
                        0,
                        0,
                        {
                            "key": "x_where",
                            "name": "Where",
                            "question_type": "text",
                            "value_text": "Kitchen",
                            "condition_key": "x_leak",
                            "condition_values": ["yes"],
                        },
                    ),
                    # Pointing at nothing: it is there to read.
                    (
                        0,
                        0,
                        {
                            "name": "Other",
                            "question_type": "text",
                            "value_text": "Dry",
                            "condition_key": "x_gone",
                        },
                    ),
                ],
            }
        )
        self.assertEqual(sheet.shown_answer_ids.mapped("name"), ["Leak", "Other"])
        self.assertEqual(sheet.progress, "2/2")
        self.assertNotIn("Kitchen", self.report(order))

    def job_without_questions(self):
        return self.order(person=self.tech)
