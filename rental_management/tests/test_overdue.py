from datetime import timedelta

from freezegun import freeze_time

from odoo import fields
from odoo.tests import new_test_user, tagged

from .common import RentalCommon


@tagged("post_install", "-at_install")
class TestOverdue(RentalCommon):
    def setUp(self):
        super().setUp()
        # Tests run as OdooBot, which is inactive and never gets reminders.
        self.booking = self._create_booking(
            10, 12, user_id=self.env.ref("base.user_admin").id
        )
        self.booking.action_confirm()

    def _run_cron(self, day):
        with freeze_time(day):
            self.env["rental.booking"]._cron_flag_overdue()

    def test_flagged_the_day_after_the_end_date(self):
        with freeze_time("2040-03-10"):
            self.booking.action_pick_up()
        self._run_cron("2040-03-12")
        self.assertFalse(self.booking.is_overdue)
        self._run_cron("2040-03-13")
        self.assertTrue(self.booking.is_overdue)
        self.assertEqual(self.booking.activity_ids.user_id, self.booking.user_id)

    def test_one_reminder_only_and_removed_on_return(self):
        with freeze_time("2040-03-10"):
            self.booking.action_pick_up()
        self._run_cron("2040-03-13")
        self._run_cron("2040-03-14")
        self.assertEqual(len(self.booking.activity_ids), 1)
        with freeze_time("2040-03-14"):
            self.booking.action_return()
        self.assertFalse(self.booking.is_overdue)
        self.assertFalse(self.booking.activity_ids)

    def test_extending_clears_the_flag(self):
        with freeze_time("2040-03-10"):
            self.booking.action_pick_up()
        self._run_cron("2040-03-13")
        with freeze_time("2040-03-13"):
            self.booking.date_end = fields.Date.today() + timedelta(days=2)
        self.assertFalse(self.booking.is_overdue)
        self.assertFalse(self.booking.activity_ids)

    def test_not_picked_up_is_not_overdue(self):
        self._run_cron("2040-03-20")
        self.assertFalse(self.booking.is_overdue)

    def test_responsible_without_access_does_not_break_the_cron(self):
        self.booking.user_id = new_test_user(
            self.env, "rental_moved_staff", groups="rental_management.group_rental_user"
        )
        with freeze_time("2040-03-10"):
            self.booking.action_pick_up()
        self._run_cron("2040-03-13")
        self.assertTrue(self.booking.is_overdue)
        self.assertFalse(self.booking.activity_ids)

    def test_reminder_when_already_late_at_pick_up(self):
        """The flag is set before the cron runs, but the reminder must follow."""
        with freeze_time("2040-03-14"):
            self.booking.action_pick_up()
            self.assertTrue(self.booking.is_overdue)
        self._run_cron("2040-03-15")
        self.assertEqual(len(self.booking.activity_ids), 1)

    def test_new_reminder_when_an_extension_also_expires(self):
        with freeze_time("2040-03-10"):
            self.booking.action_pick_up()
        self._run_cron("2040-03-13")
        with freeze_time("2040-03-13"):
            self.booking.date_end = "2040-03-15"
        self._run_cron("2040-03-16")
        self.assertEqual(len(self.booking.activity_ids), 1)
