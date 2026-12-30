# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models
from odoo.http import request

# Read by the page, also without a connection: whose work it may show.
COOKIE = "pan_fsm_owner"
NOBODY = "-"
LOGOUT = ("/web/session/logout", "/web/session/destroy")
YEAR = 365 * 24 * 3600


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    @classmethod
    def _post_dispatch(cls, response):
        cls._pan_say_whose_phone()
        return super()._post_dispatch(response)

    @classmethod
    def _pan_say_whose_phone(cls):
        """Who is logged in here changed: the page has to know before it shows anything.
        In every answer, for there are many ways to log in. A session that expired is
        still the same person."""
        known = request.cookies.get(COOKIE)
        if request.session.uid:
            if request.env.uid != request.session.uid:
                return  # an address for everybody does not look who it is
            user = request.env.user
            if user._pan_offline_user():
                owner = user._pan_offline_owner()
            else:
                owner = known and NOBODY
        elif request.httprequest.path in LOGOUT:
            owner = known and NOBODY
        else:
            return
        if owner and owner != known:
            request.future_response.set_cookie(
                COOKIE,
                owner,
                max_age=YEAR,
                httponly=False,
                samesite="Lax",
                secure=request.httprequest.scheme == "https",
            )
