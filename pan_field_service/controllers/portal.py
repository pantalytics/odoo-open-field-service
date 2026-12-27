# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re

from odoo import http
from odoo.addons.portal.controllers.portal import CustomerPortal
from odoo.addons.portal.controllers.portal import pager as portal_pager
from odoo.fields import Domain
from odoo.http import content_disposition, request

from ..models.fsm_order_finish import REPORT
from ..models.images import is_picture

# A signature of a pad is some tens of kB. In base64.
LARGEST_SIGNATURE = 4 * 1024 * 1024
LONGEST_NAME = 100


class WorkOrderPortal(CustomerPortal):
    """Work orders for the customer. Nobody has a right on the model for this: every
    order that leaves here was found by ``_pan_portal_domain`` or by its token."""

    # Which orders

    def _pan_work_orders(self):
        """The orders to look in, and whose they are."""
        user = request.env.user
        orders = request.env["fsm.order"].with_context(active_test=False)
        mine = orders._pan_portal_domain(user.partner_id)
        mine &= Domain("company_id", "in", request.env.companies.ids)
        if user.share:
            return orders.sudo(), mine
        # A colleague sees here no more than in Odoo.
        if not orders.has_access("read"):
            return orders.sudo(), Domain.FALSE
        found = orders.sudo().search(mine)
        allowed = orders.search(Domain("id", "in", found.ids))
        return orders.sudo(), Domain("id", "in", allowed.ids)

    def _pan_work_order(self, order_id, access_token=None):
        """This order, as superuser, or nothing when it is not theirs."""
        if access_token:
            order = request.env["fsm.order"]._pan_portal_by_token(
                order_id, access_token
            )
            if order:
                return order
        if request.env.user._is_public():
            return request.env["fsm.order"].sudo().browse()
        orders, mine = self._pan_work_orders()
        return orders.search(mine & Domain("id", "=", order_id), limit=1).sudo()

    # The home page

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        if "pan_work_order_count" in counters:
            orders, mine = self._pan_work_orders()
            values["pan_work_order_count"] = orders.search_count(mine)
        return values

    @http.route()
    def counters(self, counters, **kw):
        """OCA's fieldservice_portal has a page with the same orders. One entry is
        enough, and theirs stays for who has nothing in ours."""
        theirs = "fsm_order_count" in counters
        if theirs:
            orders, mine = self._pan_work_orders()
            if orders.search_count(mine, limit=1):
                counters = [name for name in counters if name != "fsm_order_count"]
                return super().counters(counters, **kw) | {"fsm_order_count": 0}
        return super().counters(counters, **kw)

    # The list

    def _pan_searchbar(self):
        _ = request.env._
        sortings = {
            "date": {
                "label": _("Planned"),
                "order": "scheduled_date_start desc nulls last, id desc",
            },
            "name": {"label": _("Number"), "order": "name desc, id desc"},
            "location": {"label": _("Location"), "order": "location_id, id desc"},
        }
        done = Domain("stage_id.is_invoiceable", "=", True)
        filters = {
            "all": {"label": _("All"), "domain": Domain.TRUE},
            "open": {"label": _("Open"), "domain": Domain("is_closed", "=", False)},
            "to_sign": {
                "label": _("To sign"),
                "domain": done
                & Domain("is_closed", "=", True)
                & Domain("pan_sign_asked_on", "!=", False)
                & Domain("signed_on", "=", False),
            },
            "done": {
                "label": _("Done"),
                "domain": done & Domain("is_closed", "=", True),
            },
        }
        inputs = {
            "all": {"input": "all", "label": _("Search in All")},
            "name": {"input": "name", "label": _("Search in Number")},
            "subject": {"input": "subject", "label": _("Search in Subject")},
            "location": {"input": "location", "label": _("Search in Location")},
        }
        return sortings, filters, inputs

    def _pan_search_domain(self, search, search_in):
        where = {
            "name": ["name"],
            "subject": ["pan_title"],
            "location": [
                "location_id.complete_name",
                "location_id.street",
                "location_id.city",
            ],
        }
        names = where.get(search_in) or sum(where.values(), [])
        return Domain.OR([Domain(name, "ilike", search) for name in names])

    @http.route(
        ["/my/work_orders", "/my/work_orders/page/<int:page>"],
        type="http",
        auth="user",
        website=True,
        readonly=True,
    )
    def pan_work_orders(
        self, page=1, sortby=None, filterby=None, search=None, search_in="all", **kw
    ):
        sortings, filters, inputs = self._pan_searchbar()
        sortby = sortby if sortby in sortings else "date"
        filterby = filterby if filterby in filters else "all"
        search_in = search_in if search_in in inputs else "all"
        orders, domain = self._pan_work_orders()
        domain &= filters[filterby]["domain"]
        if search:
            domain &= self._pan_search_domain(search, search_in)
        asked = {
            "sortby": sortby,
            "filterby": filterby,
            "search": search,
            "search_in": search_in,
        }
        pager = portal_pager(
            url="/my/work_orders",
            url_args=asked,
            total=orders.search_count(domain),
            page=page,
            step=self._items_per_page,
        )
        found = orders.search(
            domain,
            order=sortings[sortby]["order"],
            limit=self._items_per_page,
            offset=pager["offset"],
        )
        values = self._prepare_portal_layout_values() | asked
        values |= {
            "page_name": "pan_work_order",
            "work_orders": found.sudo(),
            "pager": pager,
            "default_url": "/my/work_orders",
            "searchbar_sortings": sortings,
            "searchbar_filters": filters,
            "searchbar_inputs": inputs,
        }
        return request.render("pan_field_service.portal_my_work_orders", values)

    # One order. Opening it changes nothing: a mail scanner opens every link.

    @http.route(
        ["/my/work_orders/<int:order_id>"],
        type="http",
        auth="public",
        website=True,
        readonly=True,
    )
    def pan_work_order(self, order_id, access_token=None, message=None, **kw):
        order = self._pan_work_order(order_id, access_token)
        if not order:
            return self._pan_no_work_order(access_token)
        # With the token only when that is how they came in.
        by_link = order == request.env["fsm.order"]._pan_portal_by_token(
            order_id, access_token
        )
        token = f"access_token={access_token}" if by_link else ""
        report = order._pan_portal_report() if order._pan_portal_has_report() else None
        to_sign = order._pan_can_sign_online()
        values = {
            "page_name": "pan_work_order",
            "work_order": order,
            "no_breadcrumbs": request.env.user._is_public(),
            "report": report,
            "to_sign": to_sign,
            "message": message,
            "pdf_url": f"{order._pan_portal_url('/pdf')}?{token}",
            "sign_url": to_sign
            and f"{order._pan_portal_url('/sign')}?seen={order._pan_seen(report)}&{token}",
        }
        response = request.render("pan_field_service.portal_work_order", values)
        response.headers["X-Robots-Tag"] = "noindex"
        return response

    def _pan_no_work_order(self, access_token):
        """The same for a wrong link and for one that ended."""
        if not access_token:
            return request.redirect("/my")
        response = request.render(
            "pan_field_service.portal_work_order_gone", {"no_breadcrumbs": True}
        )
        response.status_code = 404
        return response

    @http.route(
        ["/my/work_orders/<int:order_id>/pdf"], type="http", auth="public", website=True
    )
    def pan_work_order_pdf(self, order_id, access_token=None, **kw):
        order = self._pan_work_order(order_id, access_token)
        if not order or not order._pan_portal_has_report():
            return self._pan_no_work_order(access_token)
        order = order._pan_as_customer_reads()
        report = order.env["ir.actions.report"].with_company(order.company_id)
        content, kind = report._render_qweb_pdf(REPORT, order.ids)
        name = re.sub(r"[^\w-]+", "_", order._get_report_base_filename())
        return request.make_response(
            content,
            headers=[
                ("Content-Type", "application/pdf" if kind == "pdf" else "text/html"),
                ("Content-Length", len(content)),
                ("Content-Disposition", content_disposition(f"{name}.{kind}")),
            ],
        )

    @http.route(
        ["/my/work_orders/<int:order_id>/sign"],
        type="jsonrpc",
        auth="public",
        website=True,
    )
    def pan_work_order_sign(self, order_id, name=None, signature=None, **kw):
        asked = request.httprequest.args
        token = asked.get("access_token")
        order = self._pan_work_order(order_id, token)
        if not order:
            return {"error": request.env._("This link does not work any more.")}
        name = name.strip() if isinstance(name, str) else ""
        if not name or len(name) > LONGEST_NAME:
            return {"error": request.env._("Fill in your name.")}
        if (
            not isinstance(signature, str)
            or not signature
            or len(signature) > LARGEST_SIGNATURE
        ):
            return {"error": request.env._("Put your signature first.")}
        if not is_picture(signature):
            return {"error": request.env._("This signature cannot be used. Try again.")}
        message = order._pan_sign_online(name, signature, asked.get("seen"))
        link = f"&access_token={token}" if token else ""
        return {
            "force_refresh": True,
            "redirect_url": f"{order._pan_portal_url()}?message={message}{link}",
        }
