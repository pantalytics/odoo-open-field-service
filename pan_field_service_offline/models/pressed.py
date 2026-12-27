# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""When a button was pressed on a phone that had no connection."""

from datetime import datetime, timedelta, timezone

KEY = "pan_pressed_at"
# How far the clock of a phone may be off, and two moments sent apart may shift.
SLACK = timedelta(minutes=2)
# What is older is for the office. What was taken over is remembered for longer
# than this, or it could be taken over twice.
OLDEST = timedelta(days=30)


class PressedAt:
    """An object of ours: a context that comes in over RPC cannot hold it, so nobody
    gives work another moment from outside."""

    def __init__(self, moment):
        self.moment = moment

    def __repr__(self):
        return f"PressedAt({self.moment})"


def from_phone(milliseconds):
    """What JavaScript calls a moment, as Odoo writes it. ValueError on what is none."""
    if type(milliseconds) not in (int, float) or not 0 < milliseconds < 1e14:
        raise ValueError("No moment")
    moment = datetime.fromtimestamp(milliseconds / 1000, timezone.utc)
    return moment.replace(microsecond=0, tzinfo=None)


def real_moment(at, sent, now):
    """When it was pressed by our clock, or None when that cannot be right.

    ``at`` and ``sent`` are by the clock of the phone. When that one is wrong now it was
    just as wrong then, so only the time in between counts."""
    at, sent = from_phone(at), from_phone(sent)
    age = sent - at
    if not -SLACK <= age <= OLDEST:
        return None
    if abs(now - sent) > SLACK:
        at = now - age
    return min(at, now)
