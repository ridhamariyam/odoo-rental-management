from odoo import fields, models


class RentalBranch(models.Model):
    _name = "rental.branch"
    _description = "Rental Branch"
    _order = "name"

    name = fields.Char(required=True)
    code = fields.Char(required=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company
    )
    user_ids = fields.Many2many(
        "res.users",
        string="Staff",
        help="Rental staff only see the branches they are listed on.",
    )
    item_ids = fields.One2many("rental.item", "branch_id", string="Items")
    item_count = fields.Integer(compute="_compute_item_count")

    _sql_constraints = [
        (
            "code_company_unique",
            "UNIQUE(code, company_id)",
            "The branch code must be unique per company.",
        ),
    ]

    def _compute_item_count(self):
        # One grouped query for all branches instead of one query per branch.
        counts = dict(
            self.env["rental.item"]._read_group(
                [("branch_id", "in", self.ids)], ["branch_id"], ["__count"]
            )
        )
        for branch in self:
            branch.item_count = counts.get(branch, 0)
