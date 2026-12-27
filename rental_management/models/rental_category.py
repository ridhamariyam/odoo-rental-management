from odoo import fields, models


class RentalCategory(models.Model):
    _name = "rental.category"
    _description = "Rental Item Category"
    _order = "name"

    name = fields.Char(required=True, translate=True)
    active = fields.Boolean(default=True)

    _sql_constraints = [
        ("name_unique", "UNIQUE(name)", "This category already exists."),
    ]
