# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import UserError
from odoo.tests import Form, new_test_user

from .common import PNG, FieldServiceCase


class TestLocations(FieldServiceCase):
    """A work order for a customer nobody made a service location for."""

    def test_new_work_order_from_a_contact(self):
        planner = new_test_user(
            self.env,
            login="planner",
            groups="fieldservice.group_fsm_dispatcher",
        )
        self.assertFalse(self.env["res.partner"].with_user(planner).has_access("write"))
        site = self.env["res.partner"].create(
            {
                "name": "Workshop",
                "type": "delivery",
                "parent_id": self.customer.id,
                "city": "Utrecht",
            }
        )
        action = site.with_user(planner).pan_action_new_work_order()
        location = self.env["fsm.location"].browse(
            action["context"]["default_location_id"]
        )
        self.assertEqual(location.partner_id, site)
        self.assertEqual(location.owner_id, self.customer)
        self.assertEqual(location.city, "Utrecht")
        self.assertEqual(site.type, "delivery", "the contact stays what it was")
        again = site.with_user(planner).pan_action_new_work_order()
        self.assertEqual(again["context"], action["context"])

    def test_the_contacts_own_site_goes_before_one_it_owns(self):
        """A customer with several sites: never one of them picked in silence."""
        self.env["fsm.location"].create(
            {"name": "Second site", "owner_id": self.customer.id}
        )
        location = self.env["fsm.location"]._pan_for_partner(self.customer)
        self.assertEqual(location.partner_id, self.customer)

    def test_known_location_is_used(self):
        action = self.customer.pan_action_new_work_order()
        self.assertEqual(action["context"]["default_location_id"], self.location.id)

    def test_a_new_location_does_not_rename_the_customer(self):
        """As an import or an AI makes one: the customer as its contact."""
        self.customer.write({"street": "Main Street 1", "city": "Utrecht"})
        was = self.customer.read(["name", "street", "city", "type"])
        by_name, by_street = self.env["fsm.location"].create(
            [
                {"name": "Workshop", "partner_id": self.customer.id},
                {
                    "partner_id": self.customer.id,
                    "owner_id": self.customer.id,
                    "street": "Dock 2",
                },
            ]
        )
        self.assertEqual(self.customer.read(["name", "street", "city", "type"]), was)
        self.assertEqual(by_name.name, "Workshop")
        self.assertEqual(by_name.street, "Main Street 1", "no other address known")
        self.assertEqual(by_street.name, self.customer.name)
        self.assertEqual((by_street.street, by_street.city), ("Dock 2", False))
        for location in by_name | by_street:
            self.assertEqual(location.owner_id, self.customer)
            self.assertEqual(location.partner_id.parent_id, self.customer)
            self.assertIn(
                location, self.env["fsm.location"]._pan_of_customer(self.customer)
            )

    def test_the_same_import_twice(self):
        fields = ["id", "name", "partner_id/.id", "owner_id/.id"]
        customer = str(self.customer.id)
        row = ["__import__.site_1", "Workshop", customer, customer]
        ids = []
        for _time in range(2):
            result = self.env["fsm.location"].load(fields, [row])
            self.assertFalse(result["messages"])
            ids += result["ids"]
            self.assertEqual(self.customer.name, "Ada Customer")
        self.assertEqual(ids[0], ids[1])
        location = self.env["fsm.location"].browse(ids[0])
        self.assertEqual(location.name, "Workshop")
        self.assertEqual(location.partner_id.parent_id, self.customer)

    def at_the_customer(self):
        """The location a work order for a customer without one gets."""
        customer = self.customer.id
        return self.env["fsm.location"].create(
            {"partner_id": customer, "owner_id": customer, "contact_id": customer}
        )

    def test_another_name_for_a_location_that_is_the_customer(self):
        self.customer.write({"street": "Main Street 1", "partner_latitude": 52.1})
        was = self.customer.read(["name", "street", "city", "type"])
        location = self.at_the_customer()
        order = self.order(location_id=location.id)
        location.write({"name": "Workshop", "city": "Delft"})
        self.assertEqual(self.customer.read(["name", "street", "city", "type"]), was)
        self.assertFalse(self.customer.fsm_location)
        self.assertEqual(
            (location.name, location.street), ("Workshop", "Main Street 1")
        )
        self.assertEqual(location.city, "Delft")
        self.assertEqual(location.partner_id.parent_id, self.customer)
        self.assertEqual(location.owner_id, self.customer)
        self.assertEqual(order.pan_customer_id, self.customer)
        # Its own contact by now: that one takes the next name.
        own = location.partner_id
        location.name = "Workshop North"
        self.assertEqual((location.partner_id, own.name), (own, "Workshop North"))
        self.assertEqual(self.customer.name, was[0]["name"])

    def test_the_same_name_or_another_address(self):
        """Then it goes on being the customer, whose address is in one place."""
        location = self.at_the_customer()
        location.write({"name": self.customer.name, "street": "Dock 2"})
        self.assertEqual(location.partner_id, self.customer)
        self.assertEqual(self.customer.street, "Dock 2")

    def test_an_import_renames_a_location_that_is_the_customer(self):
        location = self.at_the_customer()
        location.write({"partner_id": self.customer.id, "name": "Workshop"})
        self.assertEqual(self.customer.name, "Ada Customer")
        self.assertEqual(location.name, "Workshop")

    def test_an_address_takes_the_name(self):
        site = self.env["res.partner"].create(
            {"name": "Quay", "type": "delivery", "parent_id": self.customer.id}
        )
        location = self.env["fsm.location"]._pan_for_partner(site)
        location.name = "Quay 9"
        self.assertEqual((location.partner_id, site.name), (site, "Quay 9"))

    def test_the_customer_itself_as_a_location(self):
        """The same name and address, or one it does not have yet: no second contact."""
        partners = self.env["res.partner"].search_count([])
        location = self.env["fsm.location"].create(
            {
                "name": self.customer.name,
                "partner_id": self.customer.id,
                "owner_id": self.customer.id,
                "city": "Utrecht",
            }
        )
        self.assertEqual(location.partner_id, self.customer)
        self.assertEqual(self.customer.city, "Utrecht")
        self.assertEqual(self.customer.type, "contact")
        self.assertEqual(self.env["res.partner"].search_count([]), partners)

    def test_a_location_at_a_tenant_of_another_owner(self):
        landlord = self.env["res.partner"].create({"name": "Landlord"})
        location = self.env["fsm.location"].create(
            {
                "name": "Floor 3",
                "partner_id": self.customer.id,
                "owner_id": landlord.id,
            }
        )
        self.assertEqual(location.owner_id, landlord)
        self.assertEqual(location.partner_id.parent_id, self.customer)


class TestPickTheCustomer(FieldServiceCase):
    """On the order itself: the customer first, the location follows."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.planner = new_test_user(
            cls.env, login="planner", groups="fieldservice.group_fsm_dispatcher"
        )
        cls.new = cls.env["res.partner"].create(
            {"name": "Bakery", "is_company": True, "city": "Utrecht"}
        )
        cls.jan = cls.env["res.partner"].create(
            {"name": "Jan", "parent_id": cls.new.id}
        )
        cls.Order = cls.env["fsm.order"].with_user(cls.planner)
        cls.Location = cls.env["fsm.location"]

    def form(self, order=None):
        view = "fieldservice.fsm_order_form"
        return Form(self.Order if order is None else order, view=view)

    def test_a_customer_without_a_location(self):
        partners = self.env["res.partner"].search_count([])
        with self.form() as form:
            form.pan_customer_id = self.new
            self.assertFalse(form.location_id)
            form.pan_title = "The oven stays cold"
            self.assertEqual(form.pan_customer_id, self.new)
        location = form.record.location_id
        self.assertEqual(location.partner_id, self.new)
        self.assertEqual(form.record.pan_customer_id, self.new)
        self.assertEqual(form.record.city, "Utrecht")
        self.assertEqual(self.new.type, "contact")
        self.assertEqual(self.env["res.partner"].search_count([]), partners)
        # The next order goes to the same one, also for somebody who works there.
        with self.form() as form:
            form.pan_customer_id = self.jan
            self.assertEqual(form.location_id, location)
        self.assertEqual(form.record.pan_customer_id, self.new)

    def test_a_person_at_a_company_without_a_location(self):
        order = self.Order.create({"pan_customer_id": self.jan.id})
        self.assertEqual(order.location_id.partner_id, self.new)

    def test_an_address_of_the_customer(self):
        site = self.env["res.partner"].create(
            {"name": "Mill", "type": "delivery", "parent_id": self.new.id}
        )
        self.Location._pan_for_partner(self.new)
        order = self.Order.create({"pan_customer_id": site.id})
        self.assertEqual(order.location_id.partner_id, site)
        self.assertEqual(order.pan_customer_id, self.new)

    def test_the_only_location(self):
        with self.form() as form:
            form.pan_customer_id = self.customer
            self.assertEqual(form.location_id, self.location)
        self.assertEqual(form.record.location_id, self.location)

    def test_of_several_the_planner_chooses(self):
        second = self.Location.create({"name": "Second", "owner_id": self.customer.id})
        with self.assertRaisesRegex(UserError, "several locations"):
            self.Order.create({"pan_customer_id": self.customer.id})
        form = self.form()
        form.pan_customer_id = self.customer
        self.assertFalse(form.location_id)
        with self.assertRaisesRegex(AssertionError, "location_id is a required"):
            form.save()
        form.location_id = second
        self.assertEqual(form.pan_customer_id, self.customer)
        self.assertEqual(form.save().location_id, second)

    def test_the_location_first(self):
        with self.form() as form:
            form.location_id = self.location
            self.assertEqual(form.pan_customer_id, self.customer)

    def test_another_customer_on_an_order(self):
        order = self.order().with_user(self.planner)
        with self.form(order) as form:
            form.pan_customer_id = self.new
            self.assertFalse(form.location_id)
        self.assertEqual(order.location_id.partner_id, self.new)
        order.pan_customer_id = self.customer
        self.assertEqual(order.location_id, self.location)
        order.write({"pan_customer_id": self.customer.id})
        self.assertEqual(order.location_id, self.location)

    def test_not_under_a_signature(self):
        order = self.order()
        order.write({"signature": PNG, "signed_by": "Ada"})
        with self.assertRaisesRegex(UserError, "Remove the signature first"):
            order.with_user(self.planner).write({"pan_customer_id": self.new.id})

    def test_the_order_keeps_its_location(self):
        self.Location.create({"name": "Second", "owner_id": self.customer.id})
        order = self.order()
        order.with_user(self.planner).write({"pan_customer_id": self.customer.id})
        self.assertEqual(order.location_id, self.location)

    def test_found_by_customer(self):
        order = self.order()
        found = self.Order.search([("pan_customer_id", "ilike", "Ada")])
        self.assertEqual(found, order)
