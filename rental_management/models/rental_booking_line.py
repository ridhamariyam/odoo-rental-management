from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class RentalBookingLine(models.Model):
    _name = "rental.booking.line"
    _description = "Rental Booking Line"
    _order = "booking_id desc, id"
    _rec_name = "item_id"

    booking_id = fields.Many2one(
        "rental.booking", required=True, ondelete="cascade", index=True
    )
    item_id = fields.Many2one("rental.item", required=True, ondelete="restrict", index=True)
    # Computed from the item but editable: staff can give a discount, and later
    # price changes on the item do not alter existing bookings.
    rate = fields.Monetary(
        string="Daily Rate",
        compute="_compute_prices",
        store=True,
        readonly=False,
        aggregator="avg",
    )
    deposit = fields.Monetary(compute="_compute_prices", store=True, readonly=False)
    subtotal = fields.Monetary(compute="_compute_subtotal", store=True)

    # Copied from the booking so lines can be searched and grouped quickly.
    branch_id = fields.Many2one(related="booking_id.branch_id", store=True)
    company_id = fields.Many2one(related="booking_id.company_id", store=True)
    currency_id = fields.Many2one(related="booking_id.currency_id")
    partner_id = fields.Many2one(related="booking_id.partner_id", store=True)
    category_id = fields.Many2one(related="item_id.category_id", store=True)
    state = fields.Selection(related="booking_id.state", store=True)
    date_start = fields.Date(related="booking_id.date_start", store=True)
    date_end = fields.Date(related="booking_id.date_end", store=True)
    rental_days = fields.Integer(related="booking_id.rental_days", store=True)

    _sql_constraints = [
        (
            "item_once_per_booking",
            "UNIQUE(booking_id, item_id)",
            "The same item is on this booking twice.",
        ),
        ("rate_positive", "CHECK(rate >= 0)", "The daily rate cannot be negative."),
        ("deposit_positive", "CHECK(deposit >= 0)", "The deposit cannot be negative."),
    ]

    @api.depends("item_id")
    def _compute_prices(self):
        for line in self:
            line.rate = line.item_id.daily_rate
            line.deposit = line.item_id.deposit

    @api.depends("rate", "booking_id.rental_days")
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.rate * line.booking_id.rental_days

    @api.constrains("item_id", "booking_id")
    def _check_item_branch(self):
        for line in self:
            if line.item_id.branch_id != line.booking_id.branch_id:
                raise ValidationError(
                    _(
                        "%(item)s does not belong to branch %(branch)s.",
                        item=line.item_id.display_name,
                        branch=line.booking_id.branch_id.name,
                    )
                )

    @api.constrains("item_id", "booking_id")
    def _check_availability(self):
        """Also check when an item is added to a booking that is already confirmed."""
        self.booking_id._check_availability()

    def _get_occupied_until(self):
        """Last day the item is with the customer, before cleaning."""
        self.ensure_one()
        if self.state == "returned":
            return self.booking_id.return_date or self.date_end
        if self.state == "picked_up":
            # A late item is still out today, whatever the booking says.
            return max(self.date_end, fields.Date.context_today(self))
        return self.date_end

    def _get_conflict_label(self):
        """Describe a conflict without naming the other customer."""
        self.ensure_one()
        return _(
            "%(item)s: booked from %(start)s to %(end)s, plus %(buffer)s cleaning day(s)",
            item=self.item_id.display_name,
            start=fields.Date.to_string(self.date_start),
            end=fields.Date.to_string(self._get_occupied_until()),
            buffer=self.item_id.buffer_days,
        )
