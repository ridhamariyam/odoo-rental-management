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

    def action_view_bookings(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Bookings"),
            "res_model": "rental.booking",
            "view_mode": "list,form,calendar",
            "domain": [("line_ids.item_id", "=", self.id)],
        }
