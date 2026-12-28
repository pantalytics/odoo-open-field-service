# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The view type pan_map, in static/src/map."""

from odoo import api, fields, models

ATTRIBUTES = {"__validate__", "class", "js_class", "route", "string"}
ROUTES = ("person", "day")
# Where the office sees its orders.
ACTIONS = (
    "fieldservice.action_fsm_dash_order",
    "fieldservice.action_fsm_operation_order",
)


class IrUiView(models.Model):
    _inherit = "ir.ui.view"

    type = fields.Selection(
        selection_add=[("pan_map", "Map")], ondelete={"pan_map": "cascade"}
    )

    def _get_view_info(self):
        return {"pan_map": {"icon": "fa fa-map-marker"}} | super()._get_view_info()

    def _is_qweb_based_view(self, view_type):
        return view_type == "pan_map" or super()._is_qweb_based_view(view_type)

    def _validate_tag_pan_map(self, node, name_manager, node_info):
        if not node_info["validate"]:
            return
        if not hasattr(name_manager.model, "pan_map_load"):
            self._raise_view_error(
                self.env._("Only work orders have a map view."), node
            )
        unknown = set(node.attrib) - ATTRIBUTES
        if unknown or node.get("route", "person") not in ROUTES:
            self._raise_view_error(
                self.env._(
                    "A map view has the attributes string, class, js_class and route, which is person or day."
                ),
                node,
            )
        for child in node.iterchildren("*"):
            if child.tag != "field":
                self._raise_view_error(
                    self.env._("A map view holds fields, not %s", child.tag), child
                )


class IrActionsActWindowView(models.Model):
    _inherit = "ir.actions.act_window.view"

    view_mode = fields.Selection(
        selection_add=[("pan_map", "Map")], ondelete={"pan_map": "cascade"}
    )


class IrActionsActWindow(models.Model):
    _inherit = "ir.actions.act_window"

    @api.model
    def _pan_add_map(self):
        """On the actions of OCA, whose view modes are one text: what is there stays."""
        for name in ACTIONS:
            action = self.env.ref(name, raise_if_not_found=False)
            if action and "pan_map" not in action.view_mode.split(","):
                action.view_mode += ",pan_map"

    @api.model
    def _pan_take_map_away(self):
        """For the uninstall: without the view type the action would not open."""
        for action in self.search([("view_mode", "like", "pan_map")]):
            modes = [m for m in action.view_mode.split(",") if m != "pan_map"]
            action.view_mode = ",".join(modes or ["list", "form"])
