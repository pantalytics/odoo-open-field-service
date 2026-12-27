# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models


class FSMPerson(models.Model):
    _inherit = "fsm.person"

    def _pan_timeline_info(self, start, stop):
        """When each worker works, by id: closed time and the hours that fit.

        By the working hours of the employee behind the worker, with their
        days off. Without an employee by the worker's own calendar, or that of
        the company, with the days off of everybody.
        """
        info, resources = {}, self._pan_timeline_resources()
        known = self.env["resource.resource"].sudo().union(*resources.values())
        of_resource = known._pan_get_row_info(start, stop)
        for person_id, resource in resources.items():
            info[person_id] = of_resource.get(resource.id, {})
        others = self.sudo().filtered(lambda p: p.id not in resources)
        for (calendar, company), people in others.grouped(
            lambda p: (
                p.calendar_id or (p.company_id or p.env.company).resource_calendar_id,
                p.company_id or p.env.company,
            )
        ).items():
            somebody = self._pan_timeline_nobody(calendar, company)
            same = somebody._pan_get_row_info(start, stop).get(somebody.id, {})
            info.update(dict.fromkeys(people.ids, same))
        return info

    def _pan_timeline_nobody(self, calendar, company):
        """Stands for a worker who is no employee."""
        return (
            self.env["resource.resource"]
            .sudo()
            .new(
                {
                    "name": company.name,
                    "company_id": company.id,
                    "calendar_id": calendar.id,
                    "tz": calendar.tz or self.env.user.tz or "UTC",
                }
            )
        )

    def _pan_timeline_resources(self):
        """``{worker id: resource}`` of who has one: through their user, or
        through the contact when the employee has no login."""
        people = self.sudo().with_context(active_test=False)
        users = {
            person.id: person.partner_id.user_ids.filtered(lambda u: not u.share)[:1]
            for person in people
        }
        logins = self.env["res.users"].sudo().union(*users.values())
        by_user = logins._pan_get_user_resources()
        found = {}
        for person_id, user in users.items():
            if (resource := by_user.get(user.id)) and resource.id:
                found[person_id] = resource
        if "hr.employee" not in self.env:
            return found
        rest = people.filtered(lambda p: p.id not in found)
        by_contact = {}
        for employee in (
            self.env["hr.employee"]
            .sudo()
            .search([("work_contact_id", "in", rest.partner_id.ids)], order="id")
        ):
            known = by_contact.get(employee.work_contact_id.id)
            here = employee.company_id == self.env.company
            if not known or (here and known.company_id != self.env.company):
                by_contact[employee.work_contact_id.id] = employee
        for person in rest:
            if employee := by_contact.get(person.partner_id.id):
                found[person.id] = employee.resource_id
        return found
