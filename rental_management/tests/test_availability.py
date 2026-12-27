from datetime import date, timedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged

from .common import RentalCommon


@tagged("post_install", "-at_install")
class TestAvailability(RentalCommon):
    """The test item needs 2 cleaning days."""

    def setUp(self):
        super().setUp()
        self.booked = self._create_booking(10, 12)
        self.booked.action_confirm()

    def _today_booking(self, start, end):
        today = fields.Date.context_today(self.env["rental.booking"])
        return self._create_booking(
            1,
            1,
            date_start=today + timedelta(days=start),
            date_end=today + timedelta(days=end),
        )

    def test_overlap_is_blocked(self):
        for start, end in [(10, 12), (11, 11), (8, 10), (12, 20), (5, 25)]:
            with self.subTest(start=start, end=end), self.assertRaises(ValidationError):
                self._create_booking(start, end).action_confirm()

    def test_buffer_days_after(self):
        with self.assertRaises(ValidationError):
            self._create_booking(14, 15).action_confirm()
        booking = self._create_booking(15, 16)
        booking.action_confirm()
        self.assertEqual(booking.state, "confirmed")

    def test_buffer_days_before(self):
        with self.assertRaises(ValidationError):
            self._create_booking(6, 8).action_confirm()
        booking = self._create_booking(6, 7)
        booking.action_confirm()
        self.assertEqual(booking.state, "confirmed")

    def test_draft_and_cancelled_do_not_block(self):
        self._create_booking(20, 22)  # stays in draft
        self._create_booking(20, 22).action_confirm()
        self.booked.action_cancel()
        self._create_booking(10, 12).action_confirm()

    def test_picked_up_blocks(self):
        self.booked.action_pick_up()
        with self.assertRaises(ValidationError):
            self._create_booking(12, 13).action_confirm()

    def test_other_item_is_free(self):
        self._create_booking(10, 12, self._create_item("T-002")).action_confirm()

    def test_moving_a_confirmed_booking(self):
        later = self._create_booking(20, 22)
        later.action_confirm()
        with self.assertRaises(ValidationError):
            later.date_start = date(2040, 3, 13)

    def test_adding_a_busy_item_to_a_confirmed_booking(self):
        other = self._create_booking(10, 12, self._create_item("T-002"))
        other.action_confirm()
        with self.assertRaises(ValidationError):
            other.line_ids = [(0, 0, {"item_id": self.item.id})]

    def test_confirming_two_overlapping_bookings_together(self):
        pair = self._create_booking(20, 22) + self._create_booking(21, 23)
        with self.assertRaises(ValidationError):
            pair.action_confirm()

    def test_late_item_stays_blocked_until_returned(self):
        late = self._today_booking(-5, -3)
        late.action_confirm()
        upcoming = self._today_booking(0, 1)
        upcoming.action_confirm()
        # The first customer collects the item and does not bring it back.
        late.action_pick_up()
        with self.assertRaises(ValidationError):
            upcoming.action_pick_up()
        with self.assertRaises(ValidationError):
            self._today_booking(1, 1).action_confirm()
        late.action_return()
        upcoming.action_pick_up()
        self.assertEqual(upcoming.state, "picked_up")

    def test_returned_item_is_blocked_for_cleaning_only(self):
        # Booked until day 10 but back today, so only cleaning days remain.
        early = self._today_booking(0, 10)
        early.action_confirm()
        early.action_pick_up()
        early.action_return()
        with self.assertRaises(ValidationError):
            self._today_booking(2, 3).action_confirm()
        self._today_booking(3, 4).action_confirm()

    def test_wizard_filters(self):
        free = self._create_item("T-002")
        self._create_item("T-003", size="42")
        wizard = self.env["rental.availability.wizard"].create(
            {
                "date_start": date(2040, 3, 13),
                "date_end": date(2040, 3, 14),
                "category_id": self.category.id,
                "size": "38",
            }
        )
        self.assertEqual(wizard.available_item_ids, free)
        wizard.write({"date_start": date(2040, 3, 15), "date_end": date(2040, 3, 15)})
        self.assertEqual(wizard.available_item_ids, self.item + free)

    def test_wizard_creates_booking(self):
        free = self._create_item("T-002")
        wizard = self.env["rental.availability.wizard"].create(
            {"date_start": date(2040, 3, 10), "date_end": date(2040, 3, 11)}
        )
        with self.assertRaises(UserError):
            wizard.action_create_booking()
        wizard.selected_item_ids = free
        action = wizard.action_create_booking()
        form = Form(self.env["rental.booking"].with_context(**action["context"]))
        form.partner_id = self.partner
        booking = form.save()
        self.assertEqual(booking.line_ids.item_id, free)
        self.assertEqual(booking.branch_id, self.branch)
        self.assertEqual(booking.amount_total, 200)
