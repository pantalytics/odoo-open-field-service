# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import json
import re
from unittest.mock import patch

from odoo.http import Request
from odoo.tests import HttpCase, new_test_user, tagged

from ..models.ir_http import COOKIE, NOBODY
from .common import PNG, OfflineCase, Phone

JSON = {"Content-Type": "application/json"}


@tagged("post_install", "-at_install")
class TestRequests(OfflineCase, HttpCase):
    """The four addresses, as a browser asks for them."""

    def setUp(self):
        super().setUp()
        self.job = self.order(person=self.tech, pan_title="Secret boiler", start=False)

    def ask(self, route, **params):
        body = json.dumps(
            {"jsonrpc": "2.0", "method": "call", "id": 1, "params": params}
        )
        response = self.url_open(f"/field-service/{route}", data=body, headers=JSON)
        return response.json()

    def test_the_page_says_nothing_about_anybody(self):
        self.authenticate("tech", "tech")
        mine = self.url_open("/field-service/today").text
        self.authenticate(None, None)
        everybody = self.url_open("/field-service/today")
        self.assertEqual(everybody.status_code, 200)
        self.assertEqual(mine, everybody.text)
        for word in "Tess", "csrf_token", "session_info", "Secret":
            self.assertNotIn(word, mine)

    def test_the_service_worker(self):
        worker = self.url_open("/field-service/sw.js")
        self.assertIn("javascript", worker.headers["Content-Type"])
        self.assertEqual(worker.headers["Service-Worker-Allowed"], "/field-service/")
        self.assertIn("no-cache", worker.headers["Cache-Control"])
        self.assertNotRegex(worker.text, r"(?m)^(import|export) ")
        [files] = re.findall(r"^const FILES = (\[.*\]);$", worker.text, re.M)
        files = json.loads(files.replace("'", '"'))
        self.assertGreaterEqual(len(files), 3)
        for file in files:
            self.assertEqual(self.url_open(file).status_code, 200, file)
        self.assertEqual(worker.text, self.url_open("/field-service/sw.js").text)

    def test_the_manifest(self):
        manifest = self.url_open("/field-service/manifest.webmanifest").json()
        self.assertEqual(manifest["scope"], "/field-service/")
        for icon in manifest["icons"]:
            self.assertEqual(self.url_open(icon["src"]).status_code, 200)

    def test_only_who_is_logged_in(self):
        self.assertEqual(self.ask("data")["error"]["code"], 100)
        action = Phone(self, self.job).action("start")
        answer = self.ask("action", owner="x", action=action)
        self.assertEqual(answer["error"]["code"], 100)
        self.assertFalse(self.job.pan_clock_ids)

    def test_send(self):
        self.authenticate("tech", "tech")
        data = self.ask("data")["result"]
        self.assertIn(self.job.id, [order["id"] for order in data["orders"]])
        action = Phone(self, self.job).action("start")
        answer = self.ask("action", owner=data["owner"], action=action)
        self.assertEqual(answer["result"], {"done": True})
        self.env.invalidate_all()
        self.assertEqual(self.job.pan_clock_ids.user_id, self.tech_user)
        self.assertEqual(self.job.pan_clock_ids.create_uid, self.tech_user)

    def test_of_another_user(self):
        """The queue of who was logged in before is not done by who is now."""
        self.authenticate("tech2", "tech2")
        action = Phone(self, self.job).action("start")
        for owner in self.tech_user._pan_offline_owner(), None, "", 5:
            answer = self.ask("action", owner=owner, action=action)
            self.assertEqual(answer["result"], {"other": True})
        self.assertFalse(self.job.pan_clock_ids)

    def test_not_from_another_site(self):
        """A form of somebody else can send text, not JSON."""
        self.authenticate("tech", "tech")
        body = json.dumps({"jsonrpc": "2.0", "params": {}})
        for kind in "text/plain", "application/x-www-form-urlencoded":
            for route in "data", "action":
                answer = self.url_open(
                    f"/field-service/{route}", data=body, headers={"Content-Type": kind}
                )
                self.assertGreaterEqual(answer.status_code, 400)
        self.assertGreaterEqual(self.url_open("/field-service/data").status_code, 400)

    def test_too_large(self):
        self.authenticate("tech", "tech")
        owner = self.tech_user._pan_offline_owner()
        action = Phone(self, self.job).action(
            "photo", line="photo-020", name="", image="A" * (13 * 1024 * 1024)
        )
        body = {"jsonrpc": "2.0", "params": {"owner": owner, "action": action}}
        answer = self.url_open(
            "/field-service/action", data=json.dumps(body), headers=JSON
        )
        name = answer.json()["error"]["data"]["name"]
        self.assertEqual(name, "werkzeug.exceptions.RequestEntityTooLarge")
        action["data"]["image"] = PNG
        answer = self.ask("action", owner=owner, action=action)
        self.assertEqual(answer["result"], {"done": True})

    def test_an_employee_who_does_not_work_on_orders(self):
        new_test_user(self.env, login="clerk", groups="base.group_user")
        self.authenticate("clerk", "clerk")
        name = self.ask("data")["error"]["data"]["name"]
        self.assertEqual(name, "odoo.exceptions.AccessError")

    def test_whose_phone_it_is(self):
        def cookie():
            return self.opener.cookies.get(COOKIE)

        def login(name):
            # Odoo's test browser forgets its cookies when somebody logs in.
            known = [c for c in self.opener.cookies if c.name == COOKIE]
            self.authenticate(name, name)
            for one in known:
                self.opener.cookies.set_cookie(one)

        new_test_user(self.env, login="clerk", groups="base.group_user")
        self.url_open("/web/login")
        self.assertIsNone(cookie())
        login("clerk")
        self.url_open("/odoo")
        self.assertIsNone(cookie(), "nobody asked for it")
        login("tech")
        self.url_open("/odoo")
        self.assertEqual(cookie(), self.tech_user._pan_offline_owner())
        login("tech2")
        self.url_open("/field-service/today")
        self.assertEqual(cookie(), self.other_user._pan_offline_owner())
        login("clerk")
        self.url_open("/odoo")
        self.assertEqual(cookie(), NOBODY)
        login("tech")
        self.url_open("/odoo")
        # The session expired: still theirs.
        login(None)
        self.url_open("/field-service/today")
        self.assertEqual(cookie(), self.tech_user._pan_offline_owner())
        login("tech")
        csrf = Request.csrf_token(self)
        self.url_open("/web/session/logout", data={"csrf_token": csrf})
        self.assertEqual(cookie(), NOBODY)

    def test_an_error_says_no_more_than_odoo_does(self):
        self.authenticate("tech", "tech")
        owner = self.tech_user._pan_offline_owner()
        action = Phone(self, self.job).action("start")
        with (
            patch.object(
                type(self.job), "_pan_offline_do_start", side_effect=KeyError("x")
            ),
            self.assertLogs("odoo.http", "ERROR"),
        ):
            answer = self.ask("action", owner=owner, action=action)
        self.assertEqual(answer["error"]["data"]["name"], "builtins.KeyError")
        # Nothing was taken over: the phone sends it again.
        self.assertEqual(
            self.ask("action", owner=owner, action=action)["result"], {"done": True}
        )
