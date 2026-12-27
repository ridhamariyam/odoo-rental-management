from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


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
    )
    note = fields.Text(string="Notes")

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
