from datetime import date

from psycopg2 import IntegrityError

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import RentalCommon


@tagged("post_install", "-at_install")
class TestBooking(RentalCommon):
    def test_sequence(self):
        first, second = self._create_booking(1, 2), self._create_booking(1, 2)
        self.assertTrue(first.name.startswith("RB/"))
        self.assertNotEqual(first.name, second.name)

    def test_totals_count_both_days(self):
        second_item = self._create_item("T-002", daily_rate=50, deposit=80)
        booking = self._create_booking(10, 12, self.item + second_item)
        self.assertEqual(booking.rental_days, 3)
        self.assertEqual(booking.line_ids.mapped("subtotal"), [300, 150])
        self.assertEqual(booking.amount_total, 450)
        self.assertEqual(booking.deposit_total, 330)

    def test_totals_follow_dates_and_rate(self):
        booking = self._create_booking(10, 10)
        self.assertEqual(booking.amount_total, 100)
        booking.date_end = date(2040, 3, 11)
        booking.line_ids.rate = 80
        self.assertEqual(booking.amount_total, 160)

    def test_item_price_change_keeps_existing_booking(self):
        booking = self._create_booking(10, 10)
        self.env.flush_all()  # save, as the end of a real request would
        self.item.daily_rate = 999
        self.assertEqual(booking.amount_total, 100)

    def test_full_workflow(self):
        booking = self._create_booking(10, 12)
        booking.action_confirm()
        self.assertEqual(booking.state, "confirmed")
        booking.action_receive_deposit()
        booking.action_pick_up()
        self.assertEqual(booking.state, "picked_up")
        booking.action_return()
        self.assertEqual(booking.state, "returned")
        self.assertTrue(booking.return_date)
        booking.action_refund_deposit()
        self.assertEqual(booking.deposit_state, "refunded")

    def test_invalid_state_changes(self):
        booking = self._create_booking(10, 12)
        with self.assertRaises(UserError):
            booking.action_pick_up()
        with self.assertRaises(UserError):
            booking.action_return()
        booking.action_confirm()
        with self.assertRaises(UserError):
            booking.action_confirm()
        with self.assertRaises(UserError):
            booking.action_refund_deposit()
        booking.action_pick_up()
        with self.assertRaises(UserError):
            booking.action_cancel()

    def test_returned_booking_is_history(self):
        booking = self._create_booking(10, 12)
        booking.action_confirm()
        booking.action_pick_up()
        booking.action_return()
        with self.assertRaises(UserError):
            booking.date_end = date(2040, 3, 20)

    def test_cancel_and_reset(self):
        booking = self._create_booking(10, 12)
        booking.action_cancel()
        self.assertEqual(booking.state, "cancelled")
        booking.action_reset_to_draft()
        self.assertEqual(booking.state, "draft")

    def test_confirm_needs_items(self):
        with self.assertRaises(UserError):
            self._create_booking(10, 12, items=[]).action_confirm()

    def test_only_draft_or_cancelled_can_be_deleted(self):
        booking = self._create_booking(10, 12)
        booking.action_confirm()
        with self.assertRaises(UserError):
            booking.unlink()
        booking.action_cancel()
        booking.unlink()
        self.assertFalse(booking.exists())

    @mute_logger("odoo.sql_db")
    def test_end_before_start(self):
        with self.assertRaises(IntegrityError):
            self._create_booking(12, 10)

    @mute_logger("odoo.sql_db")
    def test_same_item_twice(self):
        with self.assertRaises(IntegrityError):
            self._create_booking(10, 12, [self.item, self.item])

    def test_item_from_another_branch(self):
        with self.assertRaises(ValidationError):
            self._create_booking(10, 12, branch_id=self.other_branch.id)

    def test_item_with_open_booking_cannot_change_branch(self):
        self._create_booking(10, 12)
        with self.assertRaises(ValidationError):
            self.item.branch_id = self.other_branch
