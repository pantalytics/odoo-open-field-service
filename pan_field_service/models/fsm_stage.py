# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models
from odoo.exceptions import UserError

OCA_STAGES = ("fsm_stage_new", "fsm_stage_completed", "fsm_stage_cancelled")
OUR_STAGES = ("fsm_stage_scheduled", "fsm_stage_in_progress")


class FSMStage(models.Model):
    """The stages of the setup: OCA's New, Completed (here called Done) and
    Cancelled, with Scheduled and In progress between them.

    Made once, when the module is installed, and not by a data file: Field
    Service may be in use already, with stages of its own on our sequences
    (OCA refuses a second one there), and what a manager renames or deletes
    later is theirs. An update never comes back here.
    """

    _inherit = "fsm.stage"

    @api.ondelete(at_uninstall=False)
    def _unlink_except_oca_stages(self):
        """OCA's own code asks for these by name, and its next update would
        make them again: that stops when their sequence is taken by then."""
        for name in OCA_STAGES:
            stage = self._pan_setup_record(f"fieldservice.{name}")
            if stage & self.sudo():
                raise UserError(
                    self.env._(
                        "Work orders need the stage %s. Archive it instead.", stage.name
                    )
                )

    @api.model
    def _pan_setup(self):
        Stage = self.sudo().with_context(active_test=False)
        order_stages = Stage.search([("stage_type", "=", "order")])
        closed = order_stages.filtered("is_closed").mapped("sequence")
        last = min(closed, default=80)
        taken = set(order_stages.mapped("sequence"))
        after = 10
        for name, label, wanted, color in (
            (OUR_STAGES[0], "Scheduled", 30, "#D6EAF8"),
            (OUR_STAGES[1], "In progress", 50, "#FCF3CF"),
        ):
            free = [n for n in range(after + 1, last) if n not in taken]
            free = free or [max(taken | {last}) + 1]
            sequence = min(free, key=lambda n, w=wanted: abs(n - w))
            taken.add(sequence)
            after = sequence
            stage = Stage.create(
                {
                    "name": label,
                    "sequence": sequence,
                    "stage_type": "order",
                    "custom_color": color,
                }
            )
            self.env["ir.model.data"].sudo()._update_xmlids(
                [
                    {
                        "xml_id": f"pan_field_service.{name}",
                        "record": stage,
                        "noupdate": True,
                    }
                ]
            )
        done = self._pan_setup_record("fieldservice.fsm_stage_completed")
        done.is_invoiceable = True
        if done.name == "Completed":
            done.name = "Done"
        team = self._pan_setup_record("fieldservice.fsm_team_default")
        teams = self.env["fsm.team"].sudo().with_context(active_test=False)
        if team.name == "Default Team" and not teams.search_count(
            [("name", "=", "Field Service")], limit=1
        ):
            team.name = "Field Service"
        self._pan_share_stages()

    @api.model
    def _pan_share_stages(self):
        """OCA's stages are of the company they were installed in, and nobody
        in another one could make an order: here they are for every company.
        A company that could already, with stages of its own, goes on starting
        its orders in those."""
        ours = self.browse().sudo()
        for name in OCA_STAGES:
            ours |= self._pan_setup_record(f"fieldservice.{name}")
        for name in OUR_STAGES:
            ours |= self._pan_setup_record(f"pan_field_service.{name}")
        if not ours.company_id:
            return
        starts = self.sudo().search(
            [
                ("stage_type", "=", "order"),
                ("is_default", "=", True),
                ("is_closed", "=", False),
                ("id", "not in", ours.ids),
            ]
        )
        (starts.company_id - ours.company_id).pan_own_stages = True
        ours.company_id = False

    @api.model
    def _pan_setup_record(self, xmlid):
        """A record of the setup, empty when somebody deleted it."""
        record = self.env.ref(xmlid, raise_if_not_found=False)
        model = "fsm.team" if xmlid.endswith("team_default") else "fsm.stage"
        return (record or self.env[model]).sudo()
