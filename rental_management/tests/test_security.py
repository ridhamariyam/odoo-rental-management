from datetime import date

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import Form, new_test_user, tagged
from odoo.tools import mute_logger

from .common import RentalCommon


@tagged("post_install", "-at_install")
class TestSecurity(RentalCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.staff = new_test_user(
            cls.env, "rental_test_staff", groups="rental_management.group_rental_user"
        )
        cls.manager = new_test_user(
            cls.env, "rental_test_manager", groups="rental_management.group_rental_manager"
        )
        cls.branch.user_ids = cls.staff
        cls.other_item = cls._create_item("T-S01", branch_id=cls.other_branch.id)
        cls.own_booking = cls._create_booking(1, 2)
        cls.other_booking = cls._create_booking(
            1, 2, cls.other_item, branch_id=cls.other_branch.id
        )

    def test_staff_only_see_their_branches(self):
        env = self.env(user=self.staff)
        self.assertEqual(env["rental.branch"].search([]), self.branch)
        self.assertEqual(env["rental.item"].search([]), self.item)
        self.assertEqual(env["rental.booking"].search([]), self.own_booking)
        self.assertEqual(
            env["rental.booking.line"].search([]), self.own_booking.line_ids
        )

    @mute_logger("odoo.addons.base.models.ir_rule")
    def test_staff_cannot_open_another_branch(self):
        booking = self.other_booking.with_user(self.staff)
        with self.assertRaises(AccessError):
            booking.read(["name"])
        with self.assertRaises(AccessError):
            booking.action_confirm()
        with self.assertRaises(AccessError):
            self._create_booking(
                5, 6, self.other_item, branch_id=self.other_branch.id
            ).with_user(self.staff).write({"note": "x"})

    @mute_logger("odoo.addons.base.models.ir_model", "odoo.addons.base.models.ir_rule")
    def test_staff_cannot_change_the_catalogue(self):
        with self.assertRaises(AccessError):
            self.item.with_user(self.staff).daily_rate = 1
        with self.assertRaises(AccessError):
            self.branch.with_user(self.staff).user_ids = [(4, self.manager.id)]
        with self.assertRaises(AccessError):
            self.own_booking.with_user(self.staff).unlink()

    def test_staff_can_run_a_booking(self):
        form = Form(self.env["rental.booking"].with_user(self.staff))
        self.assertEqual(form.branch_id, self.branch)
        form.partner_id = self.partner
        form.date_end = date(2040, 3, 21)
        form.date_start = date(2040, 3, 20)
        with form.line_ids.new() as line:
            line.item_id = self.item
        booking = form.save()
        booking.action_confirm()
        booking.action_pick_up()
        booking.action_return()
        self.assertEqual(booking.state, "returned")

    def test_conflict_with_a_booking_staff_cannot_see(self):
        """An old booking of the other branch still blocks a moved item."""
        self.own_booking.action_confirm()
        # Simulate history left behind by an item that changed branch.
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE rental_booking SET branch_id = %s WHERE id = %s",
            [self.other_branch.id, self.own_booking.id],
        )
        self.env.invalidate_all()
        self.assertFalse(
            self.env["rental.booking"]
            .with_user(self.staff)
            .search([("id", "=", self.own_booking.id)])
        )
        with self.assertRaises(ValidationError):
            self._create_booking(1, 2).with_user(self.staff).action_confirm()

    def test_wizard_only_offers_own_branches(self):
        wizard = self.env["rental.availability.wizard"].with_user(self.staff).create(
            {"date_start": date(2040, 3, 20), "date_end": date(2040, 3, 20)}
        )
        self.assertEqual(wizard.available_item_ids, self.item)

    def test_manager_sees_everything(self):
        env = self.env(user=self.manager)
        self.assertLessEqual(
            self.own_booking + self.other_booking, env["rental.booking"].search([])
        )
        self.other_item.with_user(self.manager).daily_rate = 120
        self.assertEqual(self.other_item.daily_rate, 120)
