from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class RentalItem(models.Model):
    """One physical item. Two identical dresses are two records."""

    _name = "rental.item"
    _description = "Rental Item"
    _inherit = ["mail.thread", "image.mixin"]
    _order = "name, code"
    _rec_names_search = ["name", "code"]

    name = fields.Char(required=True, tracking=True)
    code = fields.Char(required=True, copy=False, tracking=True)
    active = fields.Boolean(default=True)
    size = fields.Char(help="For example 38, M or One size.")
    category_id = fields.Many2one("rental.category", required=True, ondelete="restrict")
    branch_id = fields.Many2one(
        "rental.branch", required=True, ondelete="restrict", tracking=True
    )
    company_id = fields.Many2one(related="branch_id.company_id", store=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    daily_rate = fields.Monetary(required=True, tracking=True)
    deposit = fields.Monetary(tracking=True)
    buffer_days = fields.Integer(
        string="Cleaning Days",
        default=1,
        help="Days the item stays unavailable after each rental.",
    )
    description = fields.Text()
    booking_line_ids = fields.One2many("rental.booking.line", "item_id")
    booking_count = fields.Integer(compute="_compute_booking_count")

    _sql_constraints = [
        (
            "code_company_unique",
            "UNIQUE(code, company_id)",
            "The item code must be unique per company.",
        ),
        ("daily_rate_positive", "CHECK(daily_rate >= 0)", "The daily rate cannot be negative."),
        ("deposit_positive", "CHECK(deposit >= 0)", "The deposit cannot be negative."),
        ("buffer_positive", "CHECK(buffer_days >= 0)", "Cleaning days cannot be negative."),
    ]

    @api.depends("name", "code", "size")
    def _compute_display_name(self):
        for item in self:
            label = f"[{item.code}] {item.name}" if item.code else item.name
            item.display_name = f"{label} ({item.size})" if item.size else label

    def _compute_booking_count(self):
        counts = dict(
            self.env["rental.booking.line"]._read_group(
                [("item_id", "in", self.ids), ("state", "!=", "cancelled")],
                ["item_id"],
                ["__count"],
            )
        )
        for item in self:
            item.booking_count = counts.get(item, 0)

    @api.constrains("branch_id")
    def _check_branch_change(self):
        """An item with open bookings must stay in the branch that rents it out."""
        line = self.env["rental.booking.line"].sudo().search(
            [
                ("item_id", "in", self.ids),
                ("state", "in", ("draft", "confirmed", "picked_up")),
            ]
        ).filtered(lambda l: l.item_id.branch_id != l.booking_id.branch_id)[:1]
        if line:
            raise ValidationError(
                _(
                    "%(item)s cannot change branch: it is on open booking %(booking)s.",
                    item=line.item_id.display_name,
                    booking=line.booking_id.name,
                )
            )

    # ------------------------------------------------------------
    # Availability
    # ------------------------------------------------------------

    def _lock_for_booking(self):
        """Let only one transaction at a time book these items.

        Odoo transactions run in REPEATABLE READ: each one keeps seeing the
        database as it was when it started. Waiting for a lock is therefore not
        enough, because after the wait we still would not see the booking that
        the other transaction just saved. The UPDATE changes no value, but it
        makes PostgreSQL raise a serialization error in the transaction that
        waited. Odoo then retries that whole request with fresh data.
        """
        if not self:
            return
        # Always lock in the same order, so two bookings cannot deadlock.
        self.env.cr.execute(
            "SELECT id FROM rental_item WHERE id IN %s ORDER BY id FOR UPDATE",
            [tuple(self.ids)],
        )
        self.env.cr.execute(
            "UPDATE rental_item SET write_date = write_date WHERE id IN %s",
            [tuple(self.ids)],
        )

    def _find_conflicting_lines(self, date_start, date_end, ignore_booking=None):
        """Return the booking lines that keep these items busy in the period.

        Two bookings of an item need at least ``buffer_days`` free days between
        them. sudo() is needed because a conflict must be found even if the
        user is not allowed to read the other booking.
        """
        if not self:
            return self.env["rental.booking.line"]
        max_buffer = timedelta(days=max(self.mapped("buffer_days")))
        domain = [
            ("item_id", "in", self.ids),
            ("state", "in", ("confirmed", "picked_up", "returned")),
            ("date_start", "<=", date_end + max_buffer),
            # Skip old history. The exact check for each item is done below.
            "|",
            "|",
            ("state", "=", "picked_up"),
            ("date_end", ">=", date_start - max_buffer),
            ("booking_id.return_date", ">=", date_start - max_buffer),
        ]
        if ignore_booking:
            domain.append(("booking_id", "not in", ignore_booking.ids))

        def overlaps(line):
            buffer = timedelta(days=line.item_id.buffer_days)
            return (
                line.date_start <= date_end + buffer
                and line._get_occupied_until() + buffer >= date_start
            )

        return self.env["rental.booking.line"].sudo().search(domain).filtered(overlaps)

    def _filter_available(self, date_start, date_end):
        return self - self._find_conflicting_lines(date_start, date_end).item_id.sudo(
            self.env.su
        )

    def action_view_bookings(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Bookings"),
            "res_model": "rental.booking",
            "view_mode": "list,form,calendar",
            "domain": [("line_ids.item_id", "=", self.id)],
        }
