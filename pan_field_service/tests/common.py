# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from contextlib import contextmanager

from odoo.tests import freeze_time, new_test_user
from odoo.tests.common import TransactionCase

# A small PNG: what the signature widget saves, only smaller.
PNG = b"iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAFElEQVR4nGPUiDrBgA0wYRUdtBIABbMBWhzDM6AAAAAASUVORK5CYII="


class FieldServiceCase(TransactionCase):
    """A customer with a service location, and two technicians."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.tech_user = new_test_user(
            cls.env,
            login="tech",
            name="Tess Technician",
            email="tess@example.com",
            groups="pan_field_service.group_technician",
            tz="Europe/Amsterdam",
        )
        cls.other_user = new_test_user(
            cls.env,
            login="tech2",
            name="Otto Other",
            groups="pan_field_service.group_technician",
            tz="Europe/Amsterdam",
        )
        Person = cls.env["fsm.person"]
        cls.tech = Person.create({"partner_id": cls.tech_user.partner_id.id})
        cls.other = Person.create({"partner_id": cls.other_user.partner_id.id})
        cls.customer = cls.env["res.partner"].create(
            {
                "name": "Ada Customer",
                "email": "ada@customer.example.com",
                "phone": "+31 20 123 4567",
                "is_company": True,
            }
        )
        cls.location = cls.env["fsm.location"].create(
            {
                "name": "Ada Customer, main office",
                "owner_id": cls.customer.id,
                "street": "Keizersgracht 1",
                "zip": "1015 CJ",
                "city": "Amsterdam",
                "country_id": cls.env.ref("base.nl").id,
            }
        )

    @contextmanager
    def at(self, when):
        """Run the block at ``when`` (UTC): Python's clock and the database's."""
        with freeze_time(when):
            self.env.cr._now = None
            try:
                yield
            finally:
                self.env.cr._now = None

    @classmethod
    def load_a_chart(cls):
        """A database without a localization has no journals yet."""
        company = cls.env.company
        if not cls.env["account.journal"].search_count(
            [("type", "=", "sale"), ("company_id", "=", company.id)]
        ):
            cls.env["account.chart.template"].try_loading("generic_coa", company)

    @classmethod
    def make_employees(cls):
        """Start asks for one when hr_timesheet is installed."""
        if "project_id" in cls.env["account.analytic.line"]._fields:
            for user in cls.tech_user | cls.other_user:
                cls.env["hr.employee"].create({"name": user.name, "user_id": user.id})

    def order(self, person=None, start="2026-12-10 08:00:00", **values):
        values.setdefault("location_id", self.location.id)
        if person is not None:
            values["person_id"] = person.id
        if start:
            values["scheduled_date_start"] = start
        return self.env["fsm.order"].create(values)

    def as_tech(self, order):
        return order.with_user(self.tech_user)
