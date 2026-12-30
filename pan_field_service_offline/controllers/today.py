# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import hashlib
import re

from odoo import http
from odoo.exceptions import AccessError
from odoo.http import request
from odoo.tools import file_open

MODULE = "pan_field_service_offline"
# One photo at most, as text.
MOST = 12 * 1024 * 1024
FONT = "/web/static/src/libs/fontawesome/fonts/fontawesome-webfont.woff2?v=4.7.0"
# Of the page as well: in one file, for not every browser takes modules here.
SHARED = ("apply.js", "store.js", "sender.js")


class Today(http.Controller):
    """The page of a technician without a connection.

    The page, its files and the service worker hold nothing of anybody and are for
    everybody, so that a session that expired takes nothing away. What is on the orders
    comes and goes by /data and /action, for who is logged in."""

    def _page(self):
        return str(
            request.env["ir.qweb"].sudo()._render("pan_field_service_offline.today")
        )

    @http.route(
        "/field-service/today",
        type="http",
        auth="public",
        methods=["GET"],
        sitemap=False,
    )
    def today(self, **_params):
        headers = [("Cache-Control", "no-cache"), ("X-Frame-Options", "SAMEORIGIN")]
        return request.make_response("<!DOCTYPE html>\n" + self._page(), headers)

    @http.route(
        "/field-service/manifest.webmanifest",
        type="http",
        auth="public",
        methods=["GET"],
        readonly=True,
        sitemap=False,
    )
    def manifest(self):
        name = request.env._("My work today")
        return request.make_json_response(
            {
                "name": name,
                "short_name": name,
                "id": "/field-service/today",
                "scope": "/field-service/",
                "start_url": "/field-service/today",
                "display": "standalone",
                "background_color": "#ffffff",
                "theme_color": "#714B67",
                "icons": [
                    {
                        "src": f"/{MODULE}/static/img/icon-{size}.png",
                        "sizes": f"{size}x{size}",
                        "type": "image/png",
                    }
                    for size in (192, 512)
                ],
            },
            {"Content-Type": "application/manifest+json"},
        )

    @http.route(
        "/field-service/sw.js",
        type="http",
        auth="public",
        methods=["GET"],
        sitemap=False,
    )
    def service_worker(self):
        page = self._page()
        files = [*re.findall(r'(?:src|href)="(/web/assets/[^"]+)"', page), FONT]
        code = []
        for name in SHARED:
            with file_open(f"{MODULE}/static/src/shared/{name}") as file:
                text = re.sub(r"^import\b[^;]*;", "", file.read(), flags=re.M)
                code.append(re.sub(r"^export ", "", text, flags=re.M))
        with file_open(f"{MODULE}/static/src/service_worker.js") as file:
            code.append(file.read())
        # Another page or other code is another service worker, and the browser takes it.
        code = "\n".join(code)
        version = hashlib.sha256(("".join(files) + page + code).encode()).hexdigest()
        body = f"const VERSION = {version[:16]!r};\nconst FILES = {files!r};\n{code}"
        return request.make_response(
            body,
            [
                ("Content-Type", "text/javascript; charset=utf-8"),
                ("Cache-Control", "no-cache"),
                ("Service-Worker-Allowed", "/field-service/"),
            ],
        )

    # JSON: a page of somebody else cannot send that here, as with every save of Odoo.

    @http.route("/field-service/data", type="jsonrpc", auth="user", methods=["POST"])
    def data(self):
        """The work to take along."""
        return request.env["fsm.order"]._pan_offline_data()

    @http.route(
        "/field-service/action",
        type="jsonrpc",
        auth="user",
        methods=["POST"],
        max_content_length=MOST,
    )
    def action(self, owner=None, action=None):
        """One thing somebody did. Only when it is still them who is logged in here."""
        if owner != request.env.user._pan_offline_owner():
            return {"other": True}
        try:
            return request.env["fsm.order"]._pan_offline_take(action)
        except AccessError as error:
            return {"refused": str(error)}
