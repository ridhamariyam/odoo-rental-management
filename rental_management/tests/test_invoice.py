from datetime import date

from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestInvoice(AccountTestInvoicingCommon):
    """Uses Odoo's own accounting test setup: a company with accounts and journals."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.groups_id += cls.env.ref("rental_management.group_rental_manager")
        cls.branch = cls.env["rental.branch"].create({"name": "Invoice", "code": "T-I"})
        category = cls.env["rental.category"].create({"name": "Invoice Test"})
        items = cls.env["rental.item"].create(
            [
                {
                    "name": name,
                    "code": code,
                    "category_id": category.id,
                    "branch_id": cls.branch.id,
                    "daily_rate": rate,
                    "deposit": 200,
                }
                for name, code, rate in [("Gown", "T-I1", 100), ("Veil", "T-I2", 15)]
            ]
        )
        cls.booking = cls.env["rental.booking"].create(
            {
                "partner_id": cls.partner_a.id,
                "branch_id": cls.branch.id,
                "date_start": date(2040, 3, 10),
                "date_end": date(2040, 3, 12),
                "line_ids": [(0, 0, {"item_id": item.id}) for item in items],
            }
        )

    def test_invoice_matches_booking(self):
        self.booking.action_confirm()
        action = self.booking.action_create_invoice()
        invoice = self.booking.invoice_ids
        self.assertEqual(action["res_id"], invoice.id)
        self.assertRecordValues(
            invoice,
            [
                {
                    "move_type": "out_invoice",
                    "state": "draft",
                    "partner_id": self.partner_a.id,
                    "invoice_origin": self.booking.name,
                    "amount_untaxed": self.booking.amount_total,
                }
            ],
        )
        self.assertEqual(invoice.invoice_line_ids.mapped("price_subtotal"), [300, 45])
        self.assertTrue(self.booking.is_invoiced)

    def test_draft_booking_cannot_be_invoiced(self):
        with self.assertRaises(UserError):
            self.booking.action_create_invoice()

    def test_no_second_invoice_until_first_is_cancelled(self):
        self.booking.action_confirm()
        self.booking.action_create_invoice()
        with self.assertRaises(UserError):
            self.booking.action_create_invoice()
        self.booking.invoice_ids.button_cancel()
        self.booking.action_create_invoice()
        self.assertEqual(len(self.booking.invoice_ids), 2)

    def test_invoiced_booking_is_locked(self):
        self.booking.action_confirm()
        self.booking.action_create_invoice()
        with self.assertRaises(UserError):
            self.booking.date_end = date(2040, 3, 20)

    def test_cancelling_a_booking(self):
        self.booking.action_confirm()
        self.booking.action_create_invoice()
        invoice = self.booking.invoice_ids
        invoice.action_post()
        with self.assertRaises(UserError):
            self.booking.action_cancel()
        invoice.button_draft()
        self.booking.action_cancel()
        self.assertEqual(invoice.state, "cancel")

    @mute_logger("odoo.addons.base.models.ir_model", "odoo.addons.base.models.ir_rule")
    def test_staff_can_invoice_only_their_own_branch(self):
        staff = new_test_user(
            self.env,
            "rental_invoice_staff",
            groups="rental_management.group_rental_user",
            company_id=self.env.company.id,
            company_ids=[(6, 0, self.env.company.ids)],
        )
        self.booking.action_confirm()
        booking = self.booking.with_user(staff)
        with self.assertRaises(AccessError):
            booking.action_create_invoice()
        self.branch.user_ids = staff
        action = booking.action_create_invoice()
        self.assertEqual(action["tag"], "display_notification")
        self.assertTrue(booking.is_invoiced)
        with self.assertRaises(AccessError):
            self.booking.invoice_ids.with_user(staff).read(["amount_total"])
