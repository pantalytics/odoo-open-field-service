# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import api, models
from odoo.exceptions import UserError

from .pressed import KEY, SLACK, PressedAt


class FSMOrder(models.Model):
    """Start and Stop of a moment that is past.

    The buttons themselves are those of the normal screen. What is checked here is what
    cannot go wrong there: that the moment fits what the server knows by now."""

    _inherit = "fsm.order"

    @api.model
    def _pan_moment(self):
        pressed = self.env.context.get(KEY)
        return (
            pressed.moment if isinstance(pressed, PressedAt) else super()._pan_moment()
        )

    def _pan_worked(self, user, start, stop):
        res = super()._pan_worked(user, start, stop)
        if stop > start:
            self.env["pan.fsm.offline.stretch"].sudo().create(
                {
                    "user_id": user.id,
                    "order_id": self.id,
                    "started_at": start,
                    "stopped_at": stop,
                }
            )
        return res

    def _pan_pressed_at(self, moment):
        return self.with_context(**{KEY: PressedAt(moment)})

    def _pan_own_clock(self):
        clocks = self.sudo().pan_clock_ids
        return clocks.filtered(lambda c: c.user_id == self.env.user)

    def _pan_offline_start(self):
        self.ensure_one()
        moment, clock = self._pan_moment(), self._pan_own_clock()
        if clock and clock.started_at > moment + SLACK:
            raise UserError(
                self.env._(
                    "Your clock on %(order)s runs since %(start)s already.",
                    order=self.name,
                    start=self._pan_format(clock.started_at),
                )
            )
        order, second = self, timedelta(seconds=1)
        there = self.env["pan.fsm.offline.stretch"]._pan_between(
            moment, moment + second
        )
        if there and there.stopped_at <= moment + SLACK:
            # The two came with another delay.
            moment = there.stopped_at
            order = self._pan_pressed_at(moment)
        elif there:
            self._pan_refuse_overlap(there)
        started = self.pan_started_at
        order.pan_action_start()
        if started and self.date_start and self.date_start > moment:
            # Somebody else started later, and that came in first.
            self.sudo().date_start = moment
        return True

    def _pan_offline_check_stop(self, data):
        """Before the clock of the user stops, by Stop or in another way. The order with
        the moment to go on with."""
        self.ensure_one()
        moment, clock = self._pan_moment(), self._pan_own_clock()
        if not clock:
            return self
        if moment < clock.started_at - SLACK:
            raise UserError(
                self.env._(
                    "Your clock on %(order)s started later, at %(start)s.",
                    order=self.name,
                    start=self._pan_format(clock.started_at),
                )
            )
        moment = max(moment, clock.started_at)
        order, stopped_at = self._pan_pressed_at(moment), data.get("stopped_at")
        forgotten = clock.with_env(order.env)._pan_is_forgotten()
        if stopped_at or not forgotten:
            there = self.env["pan.fsm.offline.stretch"]._pan_between(
                clock.started_at, stopped_at or moment
            )
            if there:
                self._pan_refuse_overlap(there)
        if stopped_at and not forgotten:
            # The phone asked, and by our rules it need not. They answered.
            if not clock.started_at < stopped_at <= moment + SLACK:
                raise UserError(
                    self.env._("You stopped after you started, and not in the future.")
                )
            order._pan_stop_clocks(clock, at=stopped_at)
        return order

    def _pan_refuse_overlap(self, stretch):
        raise UserError(
            self.env._(
                "You worked on %(order)s from %(start)s to %(stop)s already.",
                order=stretch.order_id.name,
                start=self._pan_format(stretch.started_at),
                stop=self._pan_format(stretch.stopped_at),
            )
        )

    def _pan_offline_check_others(self):
        """Signing and finishing stop everybody's clock, at a moment that is past."""
        moment = self._pan_moment()
        later = self.sudo().pan_clock_ids.filtered(lambda c: c.started_at > moment)
        later = later.filtered(lambda c: c.user_id != self.env.user)
        if later:
            raise UserError(
                self.env._(
                    "%(user)s started on %(order)s after that and is still working.",
                    user=later[0].user_id.name,
                    order=self.name,
                )
            )

    def _pan_stop_clocks(self, clocks=None, at=None):
        """The last Stop is on the order, not the one that came in last."""
        before = []
        if isinstance(self.env.context.get(KEY), PressedAt):
            before = [(o, o.pan_stopped_at, o.date_end) for o in self.sudo()]
        res = super()._pan_stop_clocks(clocks, at)
        for order, stopped_at, date_end in before:
            if stopped_at and order.pan_stopped_at < stopped_at:
                order.write({"pan_stopped_at": stopped_at, "date_end": date_end})
        return res
