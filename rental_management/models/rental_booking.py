from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import format_date


class RentalBooking(models.Model):
    _name = "rental.booking"
    _description = "Rental Booking"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date_start desc, id desc"

    name = fields.Char(string="Reference", default="New", readonly=True, copy=False)
    partner_id = fields.Many2one(
        "res.partner", string="Customer", required=True, tracking=True
    )
    branch_id = fields.Many2one(
        "rental.branch",
        required=True,
        ondelete="restrict",
        tracking=True,
        default=lambda self: self._default_branch_id(),
    )
    company_id = fields.Many2one(related="branch_id.company_id", store=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    user_id = fields.Many2one(
        "res.users", string="Responsible", default=lambda self: self.env.user, tracking=True
    )
    date_start = fields.Date(
        string="Start Date", required=True, tracking=True, default=fields.Date.context_today
    )
    date_end = fields.Date(
        string="End Date", required=True, tracking=True, default=fields.Date.context_today
    )
    return_date = fields.Date(string="Returned On", readonly=True, copy=False, tracking=True)
    rental_days = fields.Integer(
        compute="_compute_rental_days",
        store=True,
        help="Both the start day and the end day are charged.",
    )
    line_ids = fields.One2many("rental.booking.line", "booking_id", string="Items", copy=True)
    amount_total = fields.Monetary(
        string="Rental Total", compute="_compute_totals", store=True, help="Excluding taxes."
    )
    deposit_total = fields.Monetary(compute="_compute_totals", store=True)
    deposit_state = fields.Selection(
        [
            ("pending", "Not Received"),
            ("held", "Held"),
            ("refunded", "Refunded"),
            ("withheld", "Withheld"),
        ],
        string="Deposit Status",
        default="pending",
        required=True,
        readonly=True,
        copy=False,
        tracking=True,
    )
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("confirmed", "Confirmed"),
            ("picked_up", "Picked Up"),
            ("returned", "Returned"),
            ("cancelled", "Cancelled"),
        ],
        default="draft",
        required=True,
        readonly=True,
        copy=False,
        index=True,
        tracking=True,
        group_expand=True,  # show every kanban column, in workflow order
    )
    note = fields.Text(string="Notes")
    is_overdue = fields.Boolean(
        string="Overdue",
        compute="_compute_is_overdue",
        store=True,
        help="Not returned after the end date. Refreshed every day.",
    )
    overdue_reminded = fields.Boolean(readonly=True, copy=False)
    invoice_ids = fields.One2many("account.move", "rental_booking_id", string="Invoices")
    # Staff have no accounting rights, so this is computed with sudo.
    is_invoiced = fields.Boolean(
        string="Invoiced", compute="_compute_is_invoiced", compute_sudo=True
    )

    _sql_constraints = [
        (
            "dates_ordered",
            "CHECK(date_end >= date_start)",
            "The end date cannot be before the start date.",
        ),
    ]

    @api.model
    def _default_branch_id(self):
        """Preselect the branch when the user only works in one."""
        branches = self.env["rental.branch"].search(
            [("user_ids", "in", self.env.uid)], limit=2
        )
        return branches if len(branches) == 1 else False

    @api.depends("date_start", "date_end")
    def _compute_rental_days(self):
        for booking in self:
            if booking.date_start and booking.date_end:
                days = (booking.date_end - booking.date_start).days + 1
                booking.rental_days = max(days, 0)
            else:
                booking.rental_days = 0

    @api.depends("line_ids.subtotal", "line_ids.deposit")
    def _compute_totals(self):
        for booking in self:
            booking.amount_total = sum(booking.line_ids.mapped("subtotal"))
            booking.deposit_total = sum(booking.line_ids.mapped("deposit"))

    @api.depends("state", "date_end")
    def _compute_is_overdue(self):
        """Stored, so it can be searched. The passing of time does not trigger a
        recompute, which is why the daily scheduled action does it."""
        today = fields.Date.context_today(self)
        for booking in self:
            booking.is_overdue = (
                booking.state == "picked_up"
                and bool(booking.date_end)
                and booking.date_end < today
            )

    @api.depends("invoice_ids.state", "invoice_ids.payment_state")
    def _compute_is_invoiced(self):
        for booking in self:
            booking.is_invoiced = bool(booking._get_active_invoices())

    @api.constrains("branch_id", "line_ids")
    def _check_item_branches(self):
        self.line_ids._check_item_branch()

    @api.constrains("state", "date_start", "date_end")
    def _check_availability(self):
        """Refuse double bookings.

        This is a constraint and not only part of the Confirm button, so it also
        covers imports, API calls and date changes on a confirmed booking.
        """
        bookings = self.filtered(lambda b: b.state in ("confirmed", "picked_up"))
        bookings.line_ids.item_id._lock_for_booking()
        for booking in bookings:
            conflicts = booking.line_ids.item_id._find_conflicting_lines(
                booking.date_start, booking.date_end, ignore_booking=booking
            )
            if booking.state == "picked_up":
                # An item that is back may be handed over again even if the
                # previous late return used up its cleaning days.
                conflicts = conflicts.filtered(lambda l: l.state != "returned")
            if conflicts:
                raise ValidationError(
                    _("These items are not available:")
                    + "".join(f"\n- {line._get_conflict_label()}" for line in conflicts)
                )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code("rental.booking")
        return super().create(vals_list)

    def write(self, vals):
        agreed_fields = {"partner_id", "branch_id", "date_start", "date_end", "line_ids"}
        if agreed_fields & vals.keys():
            # On the server, because dates can also be dragged in the calendar.
            self._ensure_state("draft", "confirmed", "picked_up")
            for booking in self:
                if booking.is_invoiced:
                    raise UserError(
                        _(
                            "%s is already invoiced. Cancel or credit the invoice "
                            "before changing it.",
                            booking.name,
                        )
                    )
        result = super().write(vals)
        if {"state", "date_end"} & vals.keys():
            # Returned or extended: the reminder is no longer needed.
            done = self.filtered(lambda b: b.overdue_reminded and not b.is_overdue)
            done.activity_unlink(["rental_management.mail_activity_overdue_return"])
            done.write({"overdue_reminded": False})
        return result

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft_or_cancelled(self):
        if any(booking.state not in ("draft", "cancelled") for booking in self):
            raise UserError(_("Only draft or cancelled bookings can be deleted."))

    # ------------------------------------------------------------
    # State changes
    # ------------------------------------------------------------

    def _ensure_state(self, *allowed):
        """The buttons are hidden in other states, but RPC calls are not."""
        for booking in self:
            if booking.state not in allowed:
                raise UserError(
                    _(
                        "%(booking)s is %(state)s, so this action is not possible.",
                        booking=booking.name,
                        state=dict(
                            booking._fields["state"]._description_selection(self.env)
                        )[booking.state],
                    )
                )

    def action_confirm(self):
        self._ensure_state("draft")
        for booking in self:
            if not booking.line_ids:
                raise UserError(_("Add at least one item before confirming."))
        self.write({"state": "confirmed"})

    def action_pick_up(self):
        self._ensure_state("confirmed")
        self.write({"state": "picked_up"})

    def action_return(self):
        self._ensure_state("picked_up")
        self.write(
            {"state": "returned", "return_date": fields.Date.context_today(self)}
        )

    def action_cancel(self):
        self._ensure_state("draft", "confirmed")
        for booking in self:
            invoices = booking._get_active_invoices()
            if any(invoice.state == "posted" for invoice in invoices):
                raise UserError(
                    _("Credit the posted invoice of %s before cancelling.", booking.name)
                )
            invoices.button_cancel()
        self.write({"state": "cancelled"})

    def action_reset_to_draft(self):
        self._ensure_state("cancelled")
        self.write({"state": "draft"})

    # ------------------------------------------------------------
    # Deposit
    # ------------------------------------------------------------

    def _set_deposit_state(self, expected, new):
        for booking in self:
            if not booking.deposit_total or booking.deposit_state != expected:
                raise UserError(
                    _("The deposit of %s cannot be changed this way.", booking.name)
                )
        self.write({"deposit_state": new})

    def action_receive_deposit(self):
        self._ensure_state("confirmed", "picked_up")
        self._set_deposit_state("pending", "held")

    def action_refund_deposit(self):
        self._ensure_state("returned", "cancelled")
        self._set_deposit_state("held", "refunded")

    def action_withhold_deposit(self):
        self._ensure_state("returned", "cancelled")
        self._set_deposit_state("held", "withheld")

    # ------------------------------------------------------------
    # Invoicing
    # ------------------------------------------------------------

    def _get_active_invoices(self):
        """Invoices that still count: not cancelled and not fully credited."""
        return self.sudo().invoice_ids.filtered(
            lambda move: move.state != "cancel" and move.payment_state != "reversed"
        )

    def _prepare_invoice_vals(self):
        """The deposit is left out: it is money to give back, not revenue."""
        self.ensure_one()
        lang = self.partner_id.lang
        period = _(
            "%(start)s to %(end)s",
            start=format_date(self.env, self.date_start, lang_code=lang),
            end=format_date(self.env, self.date_end, lang_code=lang),
        )
        return {
            "move_type": "out_invoice",
            "partner_id": self.partner_id.id,
            "company_id": self.company_id.id,
            "currency_id": self.currency_id.id,
            "invoice_origin": self.name,
            "rental_booking_id": self.id,
            "invoice_line_ids": [
                (
                    0,
                    0,
                    {
                        "name": f"{line.item_id.display_name}, {period}",
                        "quantity": self.rental_days,
                        "price_unit": line.rate,
                    },
                )
                for line in self.line_ids
            ],
        }

    def action_create_invoice(self):
        self.ensure_one()
        self._ensure_state("confirmed", "picked_up", "returned")
        self.check_access("write")
        if self.is_invoiced:
            raise UserError(_("%s already has an invoice.", self.name))
        # sudo: staff may create this one draft without general invoicing rights.
        invoice = (
            self.env["account.move"]
            .sudo()
            .with_company(self.company_id)
            .create(self._prepare_invoice_vals())
        )
        self.message_post(body=_("Draft invoice created."))
        if self.env.user.has_group("account.group_account_invoice"):
            return self.action_view_invoice()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "success",
                "message": _("Draft invoice created. A manager can now review it."),
                "next": {"type": "ir.actions.act_window_close"},
            },
        }

    def action_view_invoice(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Invoice"),
            "res_model": "account.move",
            "view_mode": "form",
            "views": [(False, "form")],
            "res_id": self._get_active_invoices()[:1].id,
        }

    # ------------------------------------------------------------
    # Scheduled action
    # ------------------------------------------------------------

    @api.model
    def _cron_flag_overdue(self):
        """Flag late returns once and remind the responsible person."""
        bookings = self.search(
            [
                ("state", "=", "picked_up"),
                ("date_end", "<", fields.Date.context_today(self)),
                # Not is_overdue: a late pick-up is flagged before this runs.
                ("overdue_reminded", "=", False),
            ]
        )
        bookings._compute_is_overdue()
        bookings.write({"overdue_reminded": True})
        for booking in bookings:
            message = _(
                "Due back on %s and not returned yet.",
                format_date(self.env, booking.date_end),
            )
            user = booking.user_id
            # Someone may have left the branch since they made the booking.
            if user.active and booking.with_user(user).has_access("read"):
                booking.activity_schedule(
                    "rental_management.mail_activity_overdue_return",
                    user_id=user.id,
                    note=message,
                )
            else:
                booking.message_post(body=message)
