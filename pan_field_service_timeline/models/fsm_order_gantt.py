# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models
from odoo.addons.pan_field_service.models.fsm_order_signed import OFFICE
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain

WORKERS = ("pan_worker_ids", "person_id")


class FSMOrder(models.Model):
    """The timeline: a row for every worker, and what a drag may do."""

    _inherit = "fsm.order"

    # Rows

    @api.model
    def _pan_gantt_rows(self, field_name, domain, start, stop):
        if field_name not in WORKERS:
            return super()._pan_gantt_rows(field_name, domain, start, stop)
        Person = self.env["fsm.person"]
        if self._pan_technician_only():
            people, nobody = Person.search(self._pan_timeline_own()), False
        else:
            asked, nobody = self._pan_timeline_asked(domain)
            people = Person.search(
                Domain("company_id", "in", [*self.env.companies.ids, False]) & asked
            )
        rows = [
            {"id": person.id, "name": person.display_name}
            for person in people.sorted(lambda p: (p.name or "").lower())
        ]
        if nobody:
            rows.insert(0, {"id": False, "name": self.env._("Unassigned")})
        return rows

    @api.model
    def _pan_timeline_own(self):
        return Domain("partner_id.user_ids", "in", self.env.uid)

    @api.model
    def _pan_timeline_asked(self, domain):
        """Which workers get a row when the search is about workers, and
        whether nobody does. Without that everybody: who has nothing to do is
        who a planner looks for."""
        asked, nobody, any_asked = Domain.FALSE, False, False
        for condition in Domain(domain).iter_conditions():
            name, operator, value = (
                condition.field_expr,
                condition.operator,
                condition.value,
            )
            if name not in (*WORKERS, "person_ids"):
                continue
            if operator in ("=", "in"):
                values = value if operator == "in" else [value]
                values = [values] if isinstance(values, (int, str)) else list(values)
                nobody = nobody or not all(values)
                ids = [v for v in values if v and isinstance(v, int)]
                asked |= Domain("id", "in", ids)
                for text in values:
                    if isinstance(text, str):
                        asked |= Domain("display_name", "=", text)
            elif operator in ("ilike", "like") and isinstance(value, str):
                asked |= Domain("display_name", operator, value)
            else:
                continue
            any_asked = True
        return (asked, nobody) if any_asked else (Domain.TRUE, True)

    @api.model
    def _pan_gantt_row_info(self, field_name, values, start, stop):
        info = super()._pan_gantt_row_info(field_name, values, start, stop)
        if field_name not in WORKERS:
            return info
        # As for a many2one: who may read the order may read who does it.
        values.sudo().mapped("display_name")
        # A colleague on the same order, or of another company, has a row; when
        # they work is not shown.
        people = values._filtered_access("read")
        if self._pan_technician_only():
            people &= values.search(self._pan_timeline_own())
        times = people._pan_timeline_info(start, stop)
        for person in values:
            info[person.id] = {
                **info.get(person.id, {}),
                "image": f"/web/image/fsm.person/{person.id}/avatar_128",
                **times.get(person.id, {}),
            }
        return info

    # A drag

    def _pan_timeline_check(self):
        """The office plans, and not what was started, signed or closed."""
        self.check_access("write")
        if not self.env.su and not self.env.user.has_group(OFFICE):
            raise AccessError(self.env._("Only a planner changes the planning."))
        for order in self:
            if why := order._pan_timeline_why_fixed():
                raise UserError(why)

    def pan_gantt_write(self, vals, seen):
        self._pan_timeline_check()
        dates = {"scheduled_date_start", "scheduled_date_end"}
        if len(dates & set(vals)) == 1:
            # One side was dragged: with one date alone the order keeps its
            # length, and the other side would move along.
            self.ensure_one()
            vals = {**{name: self[name] for name in dates}, **vals}
        return super().pan_gantt_write(vals, seen)

    def pan_gantt_plan(self, vals, date_start, date_stop):
        self._pan_timeline_check()
        return super().pan_gantt_plan(vals, date_start, date_stop)

    def _pan_gantt_plan(self, vals):
        """An order that says how long it takes keeps that."""
        self.ensure_one()
        if self.scheduled_duration > 0:
            vals = {k: v for k, v in vals.items() if k != "scheduled_date_end"}
        return super()._pan_gantt_plan(vals)

    # The view

    @api.model
    def _get_view_cache_key(self, view_id=None, view_type="form", **options):
        key = super()._get_view_cache_key(view_id, view_type, **options)
        return (*key, self.env.user.has_group(OFFICE))

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == "pan_gantt":
            if not self.env.user.has_group(OFFICE):
                for name in ("create", "edit"):
                    arch.set(name, "0")
            if self._pan_technician_only():
                form = self.env.ref("pan_field_service.fsm_order_form_mobile")
                arch.set("form_view_id", str(form.id))
        return arch, view
