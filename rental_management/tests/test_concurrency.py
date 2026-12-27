from datetime import date

from psycopg2.errors import SerializationFailure

from odoo import SUPERUSER_ID, api
from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger


@tagged("post_install", "-at_install")
class TestConcurrentConfirm(TransactionCase):
    """Two staff members confirm the same item at the same moment.

    This needs two real database transactions, so the records are committed on
    separate cursors and removed again at the end.
    """

    def _open_env(self):
        cr = self.registry.cursor()
        self.addCleanup(cr.close)
        return api.Environment(cr, SUPERUSER_ID, {})

    def setUp(self):
        super().setUp()
        env = self._open_env()
        branch = env["rental.branch"].create({"name": "Concurrent", "code": "T-C"})
        category = env["rental.category"].create({"name": "Concurrent"})
        item = env["rental.item"].create(
            {
                "name": "Contested Gown",
                "code": "T-C1",
                "category_id": category.id,
                "branch_id": branch.id,
                "daily_rate": 100,
            }
        )
        partner = env["res.partner"].create({"name": "Concurrent Customer"})
        bookings = env["rental.booking"].create(
            [
                {
                    "partner_id": partner.id,
                    "branch_id": branch.id,
                    "date_start": date(2040, 3, 10),
                    "date_end": date(2040, 3, 12),
                    "line_ids": [(0, 0, {"item_id": item.id})],
                }
            ]
            * 2
        )
        self.booking_ids = bookings.ids
        self.created = [bookings, item, category, branch, partner]
        self.addCleanup(self._delete_records)
        env.cr.commit()

    def _delete_records(self):
        env = self._open_env()
        env["rental.booking"].browse(self.booking_ids).write({"state": "cancelled"})
        for records in self.created:
            records.with_env(env).unlink()
        env.cr.commit()

    @mute_logger("odoo.sql_db")
    def test_only_one_confirm_wins(self):
        first, second = self._open_env(), self._open_env()
        # Start both transactions before either of them confirms.
        first_booking = first["rental.booking"].browse(self.booking_ids[0])
        second_booking = second["rental.booking"].browse(self.booking_ids[1])
        self.assertEqual(first_booking.state, "draft")
        self.assertEqual(second_booking.state, "draft")

        first_booking.action_confirm()
        first.cr.commit()

        # The second transaction cannot see that booking yet. The lock stops it.
        with self.assertRaises(SerializationFailure):
            second_booking.action_confirm()
        second.cr.rollback()

        # Odoo retries the request in a new transaction, which sees the conflict.
        retry = self._open_env()
        with self.assertRaises(ValidationError):
            retry["rental.booking"].browse(self.booking_ids[1]).action_confirm()
