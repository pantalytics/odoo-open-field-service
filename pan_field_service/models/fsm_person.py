# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, UserError


class FSMPerson(models.Model):
    """A worker is somebody's login. OCA links the two through their contact,
    which its form does not show: a worker made there got a new contact, and
    the technician an empty My work."""

    _inherit = "fsm.person"

    pan_user_id = fields.Many2one(
        "res.users",
        string="User",
        compute="_compute_pan_user_id",
        inverse="_inverse_pan_user_id",
        compute_sudo=True,
        domain=[("share", "=", False)],
        help="Who signs in to see this worker's orders.",
    )

    @api.depends("partner_id.user_ids")
    def _compute_pan_user_id(self):
        for person in self:
            users = person.partner_id.with_context(active_test=False).user_ids
            person.pan_user_id = users.filtered(lambda u: not u.share)[:1]

    def _inverse_pan_user_id(self):
        for person in self:
            user = person.pan_user_id
            if not user:
                # The form of a worker without a login sends an empty user too.
                had = person.partner_id.sudo().with_context(active_test=False)
                if not had.user_ids.filtered(lambda u: not u.share):
                    continue
                raise UserError(
                    self.env._(
                        "A worker keeps their user. Archive %s instead.", person.name
                    )
                )
            if user.partner_id != person.partner_id:
                self._pan_check_manager()
                self._pan_check_user(user)
                person.partner_id = user.partner_id
                user.partner_id.sudo().fsm_person = True
            self._pan_grant_technician(user)

    @api.onchange("pan_user_id")
    def _onchange_pan_user_id(self):
        user = self.pan_user_id
        if user:
            self.name, self.email, self.phone = user.name, user.email, user.phone

    @api.model_create_multi
    def create(self, vals_list):
        people = self.browse()
        for vals in vals_list:
            user = self.env["res.users"].browse(vals.get("pan_user_id") or [])
            if user:
                people |= self._pan_create_for_user(user, vals)
            else:
                people |= super().create([vals])
        return people

    def write(self, vals):
        """The user who worked as this one cannot open the order any more to
        press Stop, nor start another: a running clock stops here."""
        clocks = self.env["pan.fsm.clock"].sudo()
        if any(
            p.partner_id.id != vals.get("partner_id", p.partner_id.id) for p in self
        ):
            self._pan_check_manager()  # it decides whose orders they are
        if "partner_id" in vals:
            clocks = clocks.search(
                [
                    "|",
                    ("order_id.person_id", "in", self.ids),
                    ("order_id.person_ids", "in", self.ids),
                ]
            )._pan_is_on_order()
        res = super().write(vals)
        (clocks - clocks._pan_is_on_order())._pan_taken_off()
        return res

    def _pan_create_for_user(self, user, vals):
        """The worker is the user's own contact. Odoo lets nobody but an
        administrator write on that, so nothing in `vals` reaches it."""
        self.check_access("create")
        self._pan_check_manager()
        self._pan_check_user(user)
        own = {
            name: value
            for name, value in vals.items()
            if name != "pan_user_id" and not self._fields[name].inherited
        }
        person = self.sudo().create({**own, "partner_id": user.partner_id.id})
        self._pan_grant_technician(user)
        return person.with_env(self.env)

    def _pan_check_manager(self):
        manager = "fieldservice.group_fsm_manager"
        if not self.env.su and not self.env.user.has_group(manager):
            raise AccessError(
                self.env._("Only a field service manager can link a worker to a user.")
            )

    def _pan_check_user(self, user):
        taken = self.sudo().with_context(active_test=False)
        if taken.search_count([("partner_id", "=", user.partner_id.id)], limit=1):
            raise UserError(self.env._("%s is already a worker.", user.name))

    @api.model
    def _pan_grant_technician(self, user):
        """The right to open their own orders, and My work today as the first
        screen, for a user who has no field service rights yet."""
        self._pan_check_manager()
        user = user.sudo()
        technician = self.env.ref("pan_field_service.group_technician")
        own = self.env.ref("fieldservice.group_fsm_user_own")
        if not (technician | own) & user.all_group_ids:
            user.group_ids = [Command.link(technician.id)]
            if not user.action_id:
                user.action_id = self.env.ref(
                    "pan_field_service.action_my_work_today_window"
                ).id
