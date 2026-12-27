from odoo.tests import tagged

from .common import RentalCommon


@tagged("post_install", "-at_install")
class TestReports(RentalCommon):
    def test_agreement_content(self):
        booking = self._create_booking(10, 12)
        html = self.env["ir.actions.report"]._render_qweb_html(
            "rental_management.report_rental_agreement", booking.ids
        )[0].decode()
        for text in (booking.name, "Test Customer", "Test Gown", "Test North", "300.00"):
            self.assertIn(text, html)

    def test_revenue_by_branch_and_item(self):
        self._create_booking(10, 12).action_confirm()
        self._create_booking(20, 20).action_confirm()
        self._create_booking(25, 26).action_cancel()
        groups = self.env["rental.booking.line"]._read_group(
            [
                ("branch_id", "=", self.branch.id),
                ("state", "in", ("confirmed", "picked_up", "returned")),
            ],
            ["branch_id", "item_id"],
            ["subtotal:sum"],
        )
        self.assertEqual(groups, [(self.branch, self.item, 400)])
