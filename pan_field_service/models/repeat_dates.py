# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""On which days a visit comes back. Counted from the first day every time, not from
the visit before: the 31st stays the 31st after a February, and a visit that somebody
moved moves no other."""

from datetime import datetime, time, timedelta
from itertools import count

import pytz
from dateutil.relativedelta import relativedelta

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def days_after(first, after, interval, unit, weekdays=()):
    """The days of the series after ``first`` and after ``after``, without an end.
    ``weekdays``: 0 is Monday, for weeks."""
    after = max(after, first)
    try:
        if unit == "week":
            yield from _weeks(first, after, interval, weekdays or [first.weekday()])
            return
        months = interval * {"day": 0, "month": 1, "year": 12}[unit]
        if months:
            passed = (after.year - first.year) * 12 + after.month - first.month
            start = passed // months
        else:
            start = (after - first).days // interval
        for n in count(max(start, 1)):
            step = (
                relativedelta(months=n * months) if months else timedelta(n * interval)
            )
            day = first + step
            if day > after:
                yield day
    except (OverflowError, ValueError):  # after the year 9999
        return


def _weeks(first, after, interval, weekdays):
    monday = first - timedelta(first.weekday())
    for n in count((after - monday).days // 7 // interval):
        for weekday in sorted(weekdays):
            day = monday + timedelta(n * interval * 7 + weekday)
            if day > after:
                yield day


def to_local(moment, tz):
    """A naive UTC moment as it is on the clock there."""
    zone = pytz.timezone(tz or "UTC")
    return pytz.utc.localize(moment).astimezone(zone).replace(tzinfo=None)


def to_utc(day, clock, tz):
    """That time on that day there: nine o'clock is nine o'clock in summer and winter.
    In the hour that the clock skips it is an hour later."""
    zone = pytz.timezone(tz or "UTC")
    moment = zone.localize(datetime.combine(day, clock or time.min), is_dst=False)
    return moment.astimezone(pytz.utc).replace(tzinfo=None)
