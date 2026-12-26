"""Unit tests for the demo application itself (independent of the laboratory)."""

import unittest
from datetime import date

from demo_app.shop import (AuthError, CouponError, PaymentError, Shop, StockError, ValidationError,
                           _percent_of)


class ShopTests(unittest.TestCase):
    def setUp(self):
        self.shop = Shop(today=date(2026, 12, 25))
        self.shop.add_product("A", "Widget", 1005, 5)
        self.shop.register("buyer", "long-enough-pw")
        self.token = self.shop.login("buyer", "long-enough-pw")

    def test_percent_rounding_is_half_up(self):
        self.assertEqual(_percent_of(1005, 10), 101)
        self.assertEqual(_percent_of(100, 5), 5)
        self.assertEqual(_percent_of(0, 20), 0)

    def test_login_rejects_bad_password(self):
        with self.assertRaises(AuthError):
            self.shop.login("buyer", "not-the-password")

    def test_stock_is_never_exceeded(self):
        self.shop.add_to_cart(self.token, "A", 5)
        with self.assertRaises(StockError):
            self.shop.add_to_cart(self.token, "A", 1)

    def test_expired_coupon_rejected(self):
        self.shop.add_coupon("OLD", 10, date(2025, 1, 1))
        with self.assertRaises(CouponError):
            self.shop.apply_coupon(self.token, "OLD")

    def test_checkout_totals_and_stock(self):
        self.shop.add_to_cart(self.token, "A", 2)
        order = self.shop.checkout(self.token)
        self.assertEqual((order.subtotal_cents, order.tax_cents, order.total_cents), (2010, 402, 2412))
        self.assertEqual(self.shop.stock("A"), 3)

    def test_declined_payment_changes_nothing(self):
        self.shop.add_to_cart(self.token, "A", 2)
        with self.assertRaises(PaymentError):
            self.shop.checkout(self.token, payment=lambda total: False)
        self.assertEqual(self.shop.stock("A"), 5)
        self.assertEqual(self.shop.all_orders(), [])

    def test_empty_cart_checkout_rejected(self):
        with self.assertRaises(ValidationError):
            self.shop.checkout(self.token)

    def test_shops_are_isolated(self):
        other = Shop()
        with self.assertRaises(ValidationError):
            other.stock("A")


if __name__ == "__main__":
    unittest.main()
