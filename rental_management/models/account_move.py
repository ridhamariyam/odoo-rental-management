from odoo import fields, models


class AccountMove(models.Model):
    # _inherit without _name adds to the existing model instead of making a new one.
    _inherit = "account.move"

    rental_booking_id = fields.Many2one(
        "rental.booking", readonly=True, copy=False, index="btree_not_null"
    )
