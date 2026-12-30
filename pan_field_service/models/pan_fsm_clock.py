# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from markupsafe import Markup

from odoo import fields, models

from . import languages
from .fsm_order_timer import FORGOTTEN_AFTER, FORGOTTEN_AFTER_MIDNIGHT


class PanFsmClock(models.Model):
    """A running clock: this user works on this order since then.

    Start makes one and Stop turns it into Time worked and deletes it, so two
    people on one order each have their own. Only written as superuser.
    """

    _name = "pan.fsm.clock"
    _description = "Running clock on a work order"
    _order = "started_at, id"

    order_id = fields.Many2one(
        "fsm.order", required=True, index=True, ondelete="cascade"
    )
    user_id = fields.Many2one("res.users", required=True, ondelete="cascade")
    started_at = fields.Datetime(required=True)

    # Two Starts at the same moment do not see each other: the database does.
    _one_per_user = models.UniqueIndex(
        "(user_id)", "You are still working on another order. Stop it first."
    )

    def _pan_is_on_order(self):
        """The clocks of who is a worker on the order."""
        return self.filtered(
            lambda clock: clock.user_id in clock.order_id._pan_workers().user_ids
        )

    def _pan_is_forgotten(self):
        """Whether to ask when the work ended, instead of billing the night."""
        self.ensure_one()
        now = self.env["fsm.order"]._pan_moment()
        hours = (now - self.started_at).total_seconds() / 3600
        day = self.order_id._pan_local_date
        overnight = day(self.user_id, now) != day(self.user_id, self.started_at)
        return hours > FORGOTTEN_AFTER or (
            overnight and hours > FORGOTTEN_AFTER_MIDNIGHT
        )

    def _pan_taken_off(self):
        """The office gave the order to somebody else."""
        self._pan_tell_it_stopped("taken")
        for order in self.order_id:
            order._pan_stop_clocks(self.filtered(lambda c, o=order: c.order_id == o))

    def _pan_tell_it_stopped(self, why):
        """Somebody else closes the order under a technician's hands, takes it
        away or lets the customer sign: they go on working and do not know it."""
        for clock in self:
            partner = clock.user_id.partner_id
            if partner == self.env.user.partner_id:
                continue
            company = clock.order_id.company_id
            lang = languages.reads(self.env, partner, company)
            _ = self.with_context(lang=lang).env._
            values = {
                "user": self.env.user.name,
                "order": clock.order_id.display_name,
            }
            if why == "taken":
                body = _(
                    "%(user)s took you off work order %(order)s. Your clock on it stopped.",
                    **values,
                )
            elif why == "signed":
                body = _(
                    "%(user)s lets the customer sign work order %(order)s. Your clock on it stopped.",
                    **values,
                )
            else:
                body = _(
                    "%(user)s closed work order %(order)s. Your clock on it stopped.",
                    **values,
                )
            clock.order_id.with_context(lang=lang).message_notify(
                partner_ids=partner.ids,
                subject=clock.order_id.display_name,
                body=Markup("<p>%s</p>") % body,
            )
