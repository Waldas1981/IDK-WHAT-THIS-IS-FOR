"""Project adapter for the demo shop: registers features, scenarios and deliberate defects."""

from __future__ import annotations

from labsandbox.adapters import ProjectAdapter
from labsandbox.faults import MutationOperator
from lab_suites.shop_scenarios import SCENARIOS

FEATURE_DOCS: dict[str, dict[str, object]] = {
    "register": {
        "description": "Create a customer account.",
        "expected": "Usernames of 3-32 [A-Za-z0-9_] and passwords of at least 8 characters are accepted; "
                    "duplicates are rejected; passwords are never stored in plaintext.",
    },
    "login": {
        "description": "Exchange credentials for a session token.",
        "dependencies": ("register",),
        "expected": "Correct credentials return a token; wrong or unknown credentials raise one generic error.",
    },
    "logout": {
        "description": "End a session.",
        "dependencies": ("login",),
        "expected": "The token is invalid immediately after logout.",
    },
    "add_product": {"description": "Add a product to the catalogue.",
                    "expected": "Validates sku, name, price and stock; rejects duplicates."},
    "list_products": {"description": "List the catalogue sorted by sku.", "dependencies": ("add_product",),
                      "expected": "Shows current prices and stock."},
    "price": {"description": "Look up a product price in cents.", "dependencies": ("add_product",),
              "expected": "Returns the stored price; rejects unknown skus."},
    "stock": {"description": "Look up remaining stock.", "dependencies": ("add_product",),
              "expected": "Returns current stock; reflects completed checkouts."},
    "add_coupon": {"description": "Define a percentage coupon.",
                   "expected": "Percent must be 1-100; codes are unique."},
    "apply_coupon": {"description": "Apply a coupon to the caller's cart.",
                     "dependencies": ("login", "add_coupon"),
                     "expected": "Known, unexpired coupons apply; unknown or expired ones are rejected."},
    "add_to_cart": {"description": "Add units of a product to the cart.",
                    "dependencies": ("login", "add_product"),
                    "expected": "Quantities of 1-100 are accepted while stock allows; everything else is rejected."},
    "remove_from_cart": {"description": "Remove a product line from the cart.", "dependencies": ("add_to_cart",),
                         "expected": "Removes an existing line; rejects absent or malformed keys."},
    "cart_summary": {"description": "Compute subtotal, discount, VAT and total in cents.",
                     "dependencies": ("add_to_cart", "apply_coupon"),
                     "expected": "Discount and VAT round half-up; empty cart totals are zero."},
    "checkout": {"description": "Turn the cart into an order.",
                 "dependencies": ("cart_summary", "add_to_cart"),
                 "expected": "Atomic: stock is decremented and an order created only after an approved payment."},
    "orders_for": {"description": "List the caller's orders.", "dependencies": ("checkout",),
                   "expected": "Shows only the caller's orders."},
    "today": {"description": "Return the clock date used for coupon expiry.",
              "expected": "Returns the injected date, or the system date when none was injected."},
    "all_orders": {"description": "List every order (administrative view).", "dependencies": ("checkout",),
                   "expected": "Contains exactly the completed orders."},
}

# Each mutant is a realistic defect expressed as an exact source replacement.
# The laboratory refuses to run a mutant whose target text does not match exactly once.
MUTATIONS: tuple[MutationOperator, ...] = (
    MutationOperator("stock_check_off_by_one", "Cart allows one unit more than the stock.",
                     "integrity", "if wanted > product.stock:", "if wanted > product.stock + 1:"),
    MutationOperator("negative_quantity_accepted", "Zero and negative cart quantities are accepted.",
                     "validation", "if not _is_int(qty) or qty <= 0 or qty > MAX_LINE_QTY:",
                     "if not _is_int(qty) or qty > MAX_LINE_QTY:"),
    MutationOperator("discount_rounds_down", "Discounts are truncated instead of rounded half-up.",
                     "logic", "rounding=decimal.ROUND_HALF_UP))", "rounding=decimal.ROUND_FLOOR))"),
    MutationOperator("coupon_expiry_inverted", "Expired coupons work; valid coupons are rejected.",
                     "logic", "self.today() > coupon.expires:", "self.today() < coupon.expires:"),
    MutationOperator("login_accepts_any_password", "Password comparison removed: auth bypass.",
                     "security", "not hmac.compare_digest(_hash_password(password, salt), digest):", "False:"),
    MutationOperator("plaintext_password_storage", "Passwords stored unhashed.",
                     "security", "self._users[username] = (salt, _hash_password(password, salt))",
                     "self._users[username] = (salt, password.encode('utf-8'))"),
    MutationOperator("username_not_validated", "Username format and length are not validated.",
                     "validation", "if not isinstance(username, str) or not USERNAME_PATTERN.fullmatch(username):",
                     "if not isinstance(username, str):"),
    MutationOperator("checkout_stock_not_committed", "Successful checkout does not decrement stock.",
                     "integrity", "self._products[sku].stock -= qty",
                     "self._products[sku].stock -= 0  # BUG: stock never decremented"),
    MutationOperator("vat_dropped", "VAT is never applied.",
                     "logic", "tax = _percent_of(taxable, VAT_PERCENT)", "tax = 0"),
    MutationOperator("declined_payment_still_orders", "A declined payment still creates an order.",
                     "integrity", 'raise PaymentError("payment declined")',
                     "pass  # BUG: declined payments are not rejected"),
    MutationOperator("remove_crashes_on_non_string", "Non-string keys reach dict lookup and crash.",
                     "crash", "if not isinstance(sku, str) or sku not in cart:", "if sku not in cart:"),
    MutationOperator("checkout_skips_stock_recheck", "Checkout does not re-verify stock before charging.",
                     "integrity", "if qty > self._products[sku].stock:",
                     "if qty > self._products[sku].stock and False:"),
)

PROJECT = ProjectAdapter(
    name="demo-shop",
    source_path="demo_app/shop.py",
    app_class_name="Shop",
    scenarios=SCENARIOS,
    feature_docs=FEATURE_DOCS,
    mutation_operators=MUTATIONS,
)
