from odoo import _, api, fields, models
from odoo.exceptions import UserError


class RentalAvailabilityWizard(models.TransientModel):
    _name = "rental.availability.wizard"
    _description = "Find Available Items"

    date_start = fields.Date(
        string="Start Date", required=True, default=fields.Date.context_today
    )
    date_end = fields.Date(
        string="End Date", required=True, default=fields.Date.context_today
    )
    branch_id = fields.Many2one("rental.branch")
    category_id = fields.Many2one("rental.category")
    size = fields.Char()
    available_item_ids = fields.Many2many(
        "rental.item", string="Available Items", compute="_compute_available_item_ids"
    )
    selected_item_ids = fields.Many2many(
        "rental.item",
        string="Items to Book",
        domain="[('id', 'in', available_item_ids)]",
        compute="_compute_selected_item_ids",
        store=True,
        readonly=False,
    )

    _sql_constraints = [
        (
            "dates_ordered",
            "CHECK(date_end >= date_start)",
            "The end date cannot be before the start date.",
        ),
    ]

    @api.depends("date_start", "date_end", "branch_id", "category_id", "size")
    def _compute_available_item_ids(self):
        for wizard in self:
            if (
                not wizard.date_start
                or not wizard.date_end
                or wizard.date_end < wizard.date_start
            ):
                wizard.available_item_ids = False
                continue
            domain = []
            if wizard.branch_id:
                domain.append(("branch_id", "=", wizard.branch_id.id))
            if wizard.category_id:
                domain.append(("category_id", "=", wizard.category_id.id))
            if wizard.size and wizard.size.strip():
                domain.append(("size", "=ilike", wizard.size.strip()))
            items = self.env["rental.item"].search(domain)
            wizard.available_item_ids = items._filter_available(
                wizard.date_start, wizard.date_end
            )

    @api.depends("available_item_ids")
    def _compute_selected_item_ids(self):
        """Drop selected items that stop matching when the filters change."""
        for wizard in self:
            wizard.selected_item_ids &= wizard.available_item_ids

    def action_create_booking(self):
        """Open a new booking form, filled in but not saved yet."""
        self.ensure_one()
        if not self.selected_item_ids:
            raise UserError(_("Select at least one item to book."))
        branch = self.selected_item_ids.branch_id
        if len(branch) > 1:
            raise UserError(_("Select items from one branch only."))
        return {
            "type": "ir.actions.act_window",
            "name": _("New Booking"),
            "res_model": "rental.booking",
            "view_mode": "form",
            "views": [(False, "form")],
            "context": {
                "default_branch_id": branch.id,
                "default_date_start": self.date_start,
                "default_date_end": self.date_end,
                "default_line_ids": [
                    (0, 0, {"item_id": item.id}) for item in self.selected_item_ids
                ],
            },
        }
