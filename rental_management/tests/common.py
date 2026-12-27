from datetime import date

from odoo.tests import TransactionCase


class RentalCommon(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.branch = cls.env["rental.branch"].create({"name": "Test North", "code": "T-N"})
        cls.other_branch = cls.env["rental.branch"].create(
            {"name": "Test South", "code": "T-S"}
        )
        cls.category = cls.env["rental.category"].create({"name": "Test Gowns"})
        cls.item = cls._create_item("T-001")
        cls.partner = cls.env["res.partner"].create({"name": "Test Customer"})

    @classmethod
    def _create_item(cls, code, **vals):
        return cls.env["rental.item"].create(
            {
                "name": "Test Gown",
                "code": code,
                "size": "38",
                "category_id": cls.category.id,
                "branch_id": cls.branch.id,
                "daily_rate": 100,
                "deposit": 250,
                "buffer_days": 2,
                **vals,
            }
        )

    @classmethod
    def _create_booking(cls, start, end, items=None, **vals):
        """Dates are day numbers in March 2040, far from any demo data."""
        items = cls.item if items is None else items
        return cls.env["rental.booking"].create(
            {
                "partner_id": cls.partner.id,
                "branch_id": cls.branch.id,
                "date_start": date(2040, 3, start),
                "date_end": date(2040, 3, end),
                "line_ids": [(0, 0, {"item_id": item.id}) for item in items],
                **vals,
            }
        )
