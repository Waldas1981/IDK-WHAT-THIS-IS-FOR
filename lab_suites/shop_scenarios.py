"""Scenarios for the demo shop.

Every scenario states the features it exercises. The health gate refuses to
run if a scenario targets an unknown feature, so nothing is tested silently
against a stale feature list.
"""

from __future__ import annotations

from datetime import date

from labsandbox.faults import FaultInjector
from labsandbox.model import Scenario
from labsandbox.simulation import PERSONALITIES, Simulation

TODAY = date(2026, 12, 25)
PASSWORD = "correct-horse-battery"


# ----- helpers ---------------------------------------------------------------

def _new_shop(ctx, *, stock: int = 10, price: int = 1005):
    shop = ctx.app_class(today=TODAY)
    shop.add_product("SKU-A", "Widget", price, stock)
    shop.add_product("SKU-B", "Gadget", 2000, 5)
    return shop


def _login(ctx, shop, name: str = "alice") -> str:
    shop.register(name, PASSWORD)
    return shop.login(name, PASSWORD)


def _contains_secret(obj, secret: str, depth: int = 0) -> bool:
    """Search application state recursively for a plaintext secret."""
    if depth > 8:
        return False
    if isinstance(obj, str):
        return secret in obj
    if isinstance(obj, (bytes, bytearray)):
        return secret.encode("utf-8") in obj
    if isinstance(obj, dict):
        return any(_contains_secret(k, secret, depth + 1) or _contains_secret(v, secret, depth + 1)
                   for k, v in obj.items())
    if isinstance(obj, (list, tuple, set, frozenset)):
        return any(_contains_secret(v, secret, depth + 1) for v in obj)
    if hasattr(obj, "__dict__"):
        return _contains_secret(vars(obj), secret, depth + 1)
    return False


# ----- unit: accounts and sessions ------------------------------------------

def username_boundaries(ctx) -> None:
    shop = _new_shop(ctx)
    ValidationError = ctx.module.ValidationError
    for name in ["ab", "a" * 33, "bad name", "bad-name", "naïve", "", "trailing\n"]:
        ctx.expect_raises(ValidationError, shop.register, name, PASSWORD)
    for name in ["abc", "a" * 32, "ok_name_1"]:
        ctx.expect_ok(shop.register, name, PASSWORD)
    ctx.expect_raises(ValidationError, shop.register, "abc", PASSWORD)  # duplicate


def password_policy(ctx) -> None:
    shop = _new_shop(ctx)
    ValidationError = ctx.module.ValidationError
    ctx.expect_raises(ValidationError, shop.register, "pwshort", "x" * 7)
    ctx.expect_ok(shop.register, "pwexact", "x" * 8)
    ctx.expect_raises(ValidationError, shop.register, "pwtype", 12345678)


def password_not_stored_plaintext(ctx) -> None:
    shop = _new_shop(ctx)
    shop.register("secure_user", PASSWORD)
    ctx.check(not _contains_secret(vars(shop), PASSWORD), "plaintext password found in application state")
    ctx.expect_ok(shop.login, "secure_user", PASSWORD)


def login_credentials(ctx) -> None:
    shop = _new_shop(ctx)
    shop.register("carol", PASSWORD)
    AuthError = ctx.module.AuthError
    wrong_password = ctx.expect_raises(AuthError, shop.login, "carol", "wrong-password-value")
    unknown_user = ctx.expect_raises(AuthError, shop.login, "nobody_here", PASSWORD)
    ctx.expect_raises(AuthError, shop.login, "carol", None)
    ctx.expect_equal(str(wrong_password), str(unknown_user), "credential errors are indistinguishable")
    token = ctx.expect_ok(shop.login, "carol", PASSWORD)
    ctx.check(isinstance(token, str) and len(token) >= 20, "login returns a session token", token_type=type(token).__name__)


def logout_invalidates_session(ctx) -> None:
    shop = _new_shop(ctx)
    token = _login(ctx, shop, "dave")
    ctx.expect_ok(shop.logout, token)
    ctx.expect_raises(ctx.module.AuthError, shop.add_to_cart, token, "SKU-A", 1)
    ctx.expect_raises(ctx.module.AuthError, shop.logout, token)
    ctx.expect_raises(ctx.module.AuthError, shop.cart_summary, "garbage-token")


# ----- unit: cart ------------------------------------------------------------

def cart_quantity_bounds(ctx) -> None:
    shop = _new_shop(ctx, stock=200)
    token = _login(ctx, shop)
    ValidationError = ctx.module.ValidationError
    for qty in (0, -1, 101, 1.5, "1", True, None):
        ctx.expect_raises(ValidationError, shop.add_to_cart, token, "SKU-A", qty)
    ctx.expect_ok(shop.add_to_cart, token, "SKU-A", 1)
    ctx.expect_ok(shop.add_to_cart, token, "SKU-A", 100)
    ctx.expect_equal(shop.cart_summary(token)["subtotal_cents"], 1005 * 101,
                     "cart holds exactly the accepted quantities")


def cart_stock_limit(ctx) -> None:
    shop = _new_shop(ctx, stock=3)
    token = _login(ctx, shop)
    ctx.expect_ok(shop.add_to_cart, token, "SKU-A", 3)  # exactly the stock is allowed
    ctx.expect_raises(ctx.module.StockError, shop.add_to_cart, token, "SKU-A", 1)  # one more is not
    ctx.expect_raises(ctx.module.ValidationError, shop.add_to_cart, token, "UNKNOWN-SKU", 1)


def remove_from_cart_rules(ctx) -> None:
    shop = _new_shop(ctx)
    token = _login(ctx, shop)
    ValidationError = ctx.module.ValidationError
    ctx.expect_raises(ValidationError, shop.remove_from_cart, token, "SKU-A")
    ctx.expect_raises(ValidationError, shop.remove_from_cart, token, ["SKU-A"])  # non-string key
    shop.add_to_cart(token, "SKU-A", 2)
    ctx.expect_ok(shop.remove_from_cart, token, "SKU-A")
    ctx.expect_equal(shop.cart_summary(token)["subtotal_cents"], 0, "removed line no longer counted")


def catalogue_validation(ctx) -> None:
    shop = ctx.app_class(today=TODAY)
    ValidationError = ctx.module.ValidationError
    ctx.expect_raises(ValidationError, shop.add_product, "", "x", 1, 1)
    ctx.expect_raises(ValidationError, shop.add_product, "SKU-N", "x", -1, 1)
    ctx.expect_raises(ValidationError, shop.add_product, "SKU-N", "x", 1.5, 1)
    ctx.expect_raises(ValidationError, shop.add_product, "SKU-N", "x", 1, -1)
    ctx.expect_ok(shop.add_product, "SKU-Z", "Zed", 100, 2)
    ctx.expect_ok(shop.add_product, "SKU-M", "Em", 50, 0)
    ctx.expect_raises(ValidationError, shop.add_product, "SKU-Z", "dup", 1, 1)
    ctx.expect_equal([row[0] for row in shop.list_products()], ["SKU-M", "SKU-Z"], "catalogue sorted by sku")
    ctx.expect_equal(shop.price("SKU-Z"), 100, "price lookup")
    ctx.expect_equal(shop.stock("SKU-M"), 0, "stock lookup")
    ctx.expect_raises(ValidationError, shop.price, "NOPE")


# ----- unit: pricing and coupons ---------------------------------------------

def coupon_expiry(ctx) -> None:
    shop = ctx.app_class(today=TODAY)
    shop.add_product("SKU-A", "Widget", 1000, 5)
    ValidationError = ctx.module.ValidationError
    shop.add_coupon("OLD", 10, date(2026, 1, 1))
    shop.add_coupon("NEW", 10, date(2027, 1, 1))
    shop.add_coupon("FOREVER", 5)
    ctx.expect_raises(ValidationError, shop.add_coupon, "BAD-ZERO", 0)
    ctx.expect_raises(ValidationError, shop.add_coupon, "BAD-HIGH", 101)
    ctx.expect_raises(ValidationError, shop.add_coupon, "NEW", 10)
    ctx.expect_equal(shop.today(), TODAY, "injected clock is used for expiry decisions")
    token = _login(ctx, shop)
    shop.add_to_cart(token, "SKU-A", 1)
    ctx.expect_raises(ctx.module.CouponError, shop.apply_coupon, token, "OLD")
    ctx.expect_raises(ctx.module.CouponError, shop.apply_coupon, token, "UNKNOWN")
    ctx.expect_raises(ctx.module.CouponError, shop.apply_coupon, token, 42)
    ctx.expect_ok(shop.apply_coupon, token, "NEW")
    ctx.expect_ok(shop.apply_coupon, token, "FOREVER")


def pricing_rounding_half_up(ctx) -> None:
    shop = ctx.app_class(today=TODAY)
    shop.add_product("SKU-M", "Mug", 1005, 25)
    shop.add_coupon("SAVE10", 10)
    token = _login(ctx, shop)
    shop.add_to_cart(token, "SKU-M", 1)
    shop.apply_coupon(token, "SAVE10")
    # 10% of 1005 is 100.5, which rounds half-up to 101. VAT on 904 is 180.8, which rounds to 181.
    ctx.expect_equal(shop.cart_summary(token), {
        "subtotal_cents": 1005, "discount_cents": 101, "tax_cents": 181, "total_cents": 1085,
    }, "half-up rounding of discount and VAT")


def vat_applied(ctx) -> None:
    shop = _new_shop(ctx)
    token = _login(ctx, shop)
    ctx.expect_equal(shop.cart_summary(token), {
        "subtotal_cents": 0, "discount_cents": 0, "tax_cents": 0, "total_cents": 0,
    }, "empty cart totals are zero")
    shop.add_to_cart(token, "SKU-B", 1)
    ctx.expect_equal(shop.cart_summary(token), {
        "subtotal_cents": 2000, "discount_cents": 0, "tax_cents": 400, "total_cents": 2400,
    }, "20% VAT applied to subtotal")


# ----- integration: checkout -------------------------------------------------

def checkout_full_purchase(ctx) -> None:
    shop = _new_shop(ctx)
    shop.add_coupon("SAVE10", 10)
    alice = _login(ctx, shop, "alice")
    bob = _login(ctx, shop, "bobby")
    shop.add_to_cart(alice, "SKU-A", 2)
    shop.apply_coupon(alice, "SAVE10")
    order = ctx.expect_ok(shop.checkout, alice)
    ctx.expect_equal(order.total_cents, 2171, "order total: 2010 - 201 discount + 362 VAT")
    ctx.expect_equal(shop.stock("SKU-A"), 8, "stock decremented by purchased quantity")
    ctx.expect_equal(len(shop.orders_for(alice)), 1, "buyer sees the order")
    ctx.expect_equal(len(shop.orders_for(bob)), 0, "orders are private to each customer")
    ctx.expect_equal(shop.cart_summary(alice), {
        "subtotal_cents": 0, "discount_cents": 0, "tax_cents": 0, "total_cents": 0,
    }, "cart and coupon cleared after purchase")


def checkout_empty_cart(ctx) -> None:
    shop = _new_shop(ctx)
    token = _login(ctx, shop)
    ctx.expect_raises(ctx.module.ValidationError, shop.checkout, token)
    ctx.expect_equal(len(shop.all_orders()), 0, "no order created for empty cart")


def checkout_stock_changed(ctx) -> None:
    shop = _new_shop(ctx, stock=3)
    alice = _login(ctx, shop, "alice")
    bob = _login(ctx, shop, "bobby")
    shop.add_to_cart(alice, "SKU-A", 3)
    shop.add_to_cart(bob, "SKU-A", 3)
    ctx.expect_ok(shop.checkout, bob)
    ctx.expect_raises(ctx.module.StockError, shop.checkout, alice)
    ctx.expect_equal(shop.stock("SKU-A"), 0, "stock not changed by the failed checkout")
    ctx.expect_equal(len(shop.all_orders()), 1, "only the successful order exists")
    ctx.expect_equal(shop.cart_summary(alice)["subtotal_cents"], 1005 * 3, "failed checkout keeps the cart")


def checkout_payment_failure_is_atomic(ctx) -> None:
    shop = _new_shop(ctx)
    token = _login(ctx, shop)
    shop.add_to_cart(token, "SKU-A", 2)
    before_stock = shop.stock("SKU-A")
    before_summary = shop.cart_summary(token)
    gateway = FaultInjector("raise", exc=ConnectionError)
    ctx.expect_raises(ctx.module.PaymentError, shop.checkout, token, payment=gateway)
    ctx.expect_equal(gateway.calls, 1, "gateway called exactly once")
    ctx.expect_equal(shop.stock("SKU-A"), before_stock, "gateway crash leaves stock unchanged")
    ctx.expect_equal(shop.all_orders(), [], "gateway crash creates no order")
    ctx.expect_equal(shop.cart_summary(token), before_summary, "gateway crash keeps the cart intact")


def checkout_payment_declined(ctx) -> None:
    shop = _new_shop(ctx)
    token = _login(ctx, shop)
    shop.add_to_cart(token, "SKU-A", 2)
    before_stock = shop.stock("SKU-A")
    PaymentError = ctx.module.PaymentError
    ctx.expect_raises(PaymentError, shop.checkout, token, payment=FaultInjector("ok", value=False))
    ctx.expect_raises(PaymentError, shop.checkout, token, payment=FaultInjector("ok", value=1))  # must be exactly True
    ctx.expect_equal(shop.stock("SKU-A"), before_stock, "declined payment leaves stock unchanged")
    ctx.expect_equal(shop.all_orders(), [], "declined payment creates no order")


def checkout_recovers_after_transient_failure(ctx) -> None:
    shop = _new_shop(ctx)
    token = _login(ctx, shop)
    shop.add_to_cart(token, "SKU-A", 2)
    gateway = FaultInjector("fail_first_n", fail_count=1)
    ctx.expect_raises(ctx.module.PaymentError, shop.checkout, token, payment=gateway)
    ctx.expect_ok(shop.checkout, token, payment=gateway)
    ctx.expect_equal(gateway.calls, 2, "retry reached the gateway")
    ctx.expect_equal(shop.stock("SKU-A"), 10 - 2, "stock decremented exactly once across the retry")
    ctx.expect_equal(len(shop.all_orders()), 1, "exactly one order after the retry")


def flaky_gateway_keeps_inventory_consistent(ctx) -> None:
    shop = _new_shop(ctx, stock=1000)
    token = _login(ctx, shop)
    succeeded = failed = 0
    for _ in range(40):
        shop.add_to_cart(token, "SKU-A", ctx.rng.randint(1, 3))
        gateway = FaultInjector("flaky", rng=ctx.rng, failure_rate=0.5)
        try:
            shop.checkout(token, payment=gateway)
            succeeded += 1
        except ctx.module.PaymentError:
            failed += 1
    ctx.event("flaky_summary", succeeded=succeeded, failed=failed)
    ctx.check(succeeded > 0 and failed > 0, "flaky gateway produced both outcomes", succeeded=succeeded, failed=failed)
    sold = sum(order.quantity("SKU-A") for order in shop.all_orders())
    ctx.expect_equal(shop.stock("SKU-A") + sold, 1000, "stock plus sold units equals initial stock")


def catalogue_reflects_sales(ctx) -> None:
    shop = _new_shop(ctx)
    token = _login(ctx, shop)
    shop.add_to_cart(token, "SKU-B", 2)
    ctx.expect_ok(shop.checkout, token)
    rows = {sku: stock for sku, _name, _price, stock in shop.list_products()}
    ctx.expect_equal(rows, {"SKU-A": 10, "SKU-B": 3}, "catalogue shows post-sale stock")


# ----- end to end ------------------------------------------------------------

def storefront_journey(ctx) -> None:
    shop = ctx.app_class(today=TODAY)
    shop.add_product("SKU-A", "Widget", 1005, 10)
    shop.add_product("SKU-B", "Gadget", 2000, 5)
    shop.add_coupon("SAVE10", 10)
    shop.register("journey_user", PASSWORD)
    token = ctx.expect_ok(shop.login, "journey_user", PASSWORD)
    ctx.expect_equal(len(shop.list_products()), 2, "browse shows the catalogue")
    shop.add_to_cart(token, "SKU-A", 1)
    shop.add_to_cart(token, "SKU-B", 1)
    shop.apply_coupon(token, "SAVE10")
    summary = shop.cart_summary(token)
    # subtotal 3005; 10% discount 300.5 -> 301; taxable 2704; VAT 540.8 -> 541; total 3245
    ctx.expect_equal(summary["discount_cents"], 301, "10% of 3005 rounds half-up to 301")
    ctx.expect_equal(summary["total_cents"], 3245, "journey total after discount and VAT")
    order = ctx.expect_ok(shop.checkout, token, payment=FaultInjector("ok", value=True))
    ctx.expect_equal(len(shop.orders_for(token)), 1, "order visible in history")
    ctx.expect_equal(order.total_cents, summary["total_cents"], "charged amount equals the summary")
    ctx.expect_ok(shop.logout, token)
    ctx.expect_raises(ctx.module.AuthError, shop.orders_for, token)


# ----- property, fuzz, simulation, stress -----------------------------------

def _half_up(amount: int, percent: int) -> int:
    """Independent oracle: round half up using integer arithmetic only."""
    return (amount * percent + 50) // 100


def property_pricing_oracle(ctx) -> None:
    shop = ctx.app_class(today=TODAY)
    token = _login(ctx, shop)
    cases = [(1005, 10), (1001, 20), (199, 50), (5, 10), (1, 50), (999, 1)]
    for _ in range(200):
        cases.append((ctx.rng.randint(1, 100_000), ctx.rng.randint(1, 100)))
    vat = ctx.module.VAT_PERCENT
    for index, (price, percent) in enumerate(cases):
        sku = f"P-{index:04d}"
        shop.add_product(sku, "Property item", price, 10**6)
        qty = ctx.rng.randint(1, 20)
        shop.add_to_cart(token, sku, qty)
        code = f"PC{index:04d}"
        shop.add_coupon(code, percent)
        shop.apply_coupon(token, code)
        subtotal = price * qty
        discount = _half_up(subtotal, percent)
        taxable = subtotal - discount
        tax = _half_up(taxable, vat)
        expected = {"subtotal_cents": subtotal, "discount_cents": discount,
                    "tax_cents": tax, "total_cents": taxable + tax}
        ctx.expect_equal(shop.cart_summary(token), expected, f"pricing case {index}")
        shop.remove_from_cart(token, sku)


FUZZ_CALLS = (
    ("register", 2), ("login", 2), ("logout", 1), ("add_to_cart", 3), ("remove_from_cart", 2),
    ("apply_coupon", 2), ("add_product", 4), ("add_coupon", 3), ("cart_summary", 1),
    ("checkout", 1), ("list_products", 0), ("orders_for", 1), ("stock", 1), ("price", 1),
)


def fuzz_untrusted_inputs(ctx) -> None:
    shop = ctx.app_class(today=TODAY)
    shop.add_product("SKU-F", "Fuzz", 100, 10**6)
    shop.add_coupon("FZ", 5)
    token = _login(ctx, shop, "fuzzer")
    hostile = [None, True, False, 0, -1, 2**63, -2**70, 1.5, float("nan"), "", " ", "x" * 2000, "\x00",
               "'; DROP TABLE users;--", "../../etc/passwd", "\u202e", [], {}, (), b"bytes", object,
               "SKU-F", "FZ", token]

    def draw():
        roll = ctx.rng.random()
        if roll < 0.6:
            return ctx.rng.choice(hostile)
        if roll < 0.8:
            return "".join(chr(ctx.rng.randrange(32, 0x2FF)) for _ in range(ctx.rng.randrange(0, 24)))
        return ctx.rng.randrange(-10**6, 10**6)

    rejected = accepted = 0
    for _ in range(300):
        method, arity = ctx.rng.choice(FUZZ_CALLS)
        args = [draw() for _ in range(arity)]
        types = [type(a).__name__ for a in args]
        ctx.event("fuzz_call", method=method, arg_types=types)
        try:
            getattr(shop, method)(*args)
            accepted += 1
        except ctx.module.ShopError:
            rejected += 1
        except Exception as exc:  # any non-domain exception on hostile input is a defect
            ctx.check(False, f"{method} raised {type(exc).__name__} on fuzzed input",
                      method=method, arg_types=types, error=str(exc)[:200])
    ctx.event("fuzz_summary", accepted=accepted, rejected=rejected)
    ctx.check(shop.stock("SKU-F") >= 0, "stock never negative after fuzzing")


def make_simulation(personality_name: str) -> Scenario:
    def run(ctx) -> None:
        sim = Simulation(ctx.module, ctx.rng, ctx.obs, app_class_name=ctx.app_class.__name__)
        counters = sim.run(PERSONALITIES[personality_name])
        ctx.check(counters["accepted"] > 0, "simulation performed at least one accepted action",
                  counters=dict(counters))
    return Scenario(
        id=f"sim.{personality_name}",
        func=run,
        features=("register", "login", "logout", "list_products", "add_product", "add_coupon", "add_to_cart",
                  "remove_from_cart", "apply_coupon", "checkout", "all_orders", "stock"),
        kind="simulation",
        tags=("integrity", "essential"),
        description=PERSONALITIES[personality_name].description,
        timeout_s=60.0,
    )


def stress_many_checkouts(ctx) -> None:
    shop = ctx.app_class(today=TODAY)
    shop.add_product("SKU-S1", "Stress one", 500, 1000)
    shop.add_product("SKU-S2", "Stress two", 700, 1000)
    sold_orders = 0
    for i in range(25):
        name = f"load_{i:03d}"
        shop.register(name, PASSWORD)
        token = shop.login(name, PASSWORD)
        shop.add_to_cart(token, ctx.rng.choice(["SKU-S1", "SKU-S2"]), ctx.rng.randint(1, 2))
        shop.checkout(token)
        sold_orders += 1
    sold = sum(o.quantity("SKU-S1") + o.quantity("SKU-S2") for o in shop.all_orders())
    remaining = shop.stock("SKU-S1") + shop.stock("SKU-S2")
    ctx.expect_equal(remaining + sold, 2000, "stock conservation under sequential load")
    ctx.expect_equal(len(shop.all_orders()), sold_orders, "one order per successful checkout")


# ----- registry of scenarios -------------------------------------------------

SCENARIOS: tuple[Scenario, ...] = (
    Scenario("unit.register.username_boundaries", username_boundaries, ("register", "add_product"),
             kind="unit", tags=("essential",), description="Username length, charset and uniqueness rules."),
    Scenario("unit.register.password_policy", password_policy, ("register",), kind="unit", tags=("essential",),
             description="Password minimum length and type."),
    Scenario("unit.register.password_not_plaintext", password_not_stored_plaintext, ("register", "login"),
             kind="unit", tags=("security", "essential"),
             description="Plaintext passwords must never appear in application state."),
    Scenario("unit.login.credentials", login_credentials, ("login", "register"), kind="unit",
             tags=("security", "essential"), description="Correct, wrong and unknown credentials."),
    Scenario("unit.session.logout_invalidates", logout_invalidates_session,
             ("logout", "login", "add_to_cart", "cart_summary"), kind="unit", tags=("security",),
             description="Logged-out tokens are rejected everywhere."),
    Scenario("unit.cart.quantity_bounds", cart_quantity_bounds, ("add_to_cart", "cart_summary", "add_product"),
             kind="unit", tags=("essential",), description="Quantity boundaries and invalid types."),
    Scenario("unit.cart.stock_limit", cart_stock_limit, ("add_to_cart", "add_product"), kind="unit",
             tags=("essential",), description="Stock boundary: exactly-enough is allowed, one more is not."),
    Scenario("unit.cart.remove_rules", remove_from_cart_rules, ("remove_from_cart", "cart_summary"), kind="unit",
             description="Removing absent or malformed lines."),
    Scenario("unit.catalogue.validation", catalogue_validation,
             ("add_product", "list_products", "price", "stock"), kind="unit",
             description="Catalogue input validation and lookups."),
    Scenario("unit.coupon.expiry", coupon_expiry, ("add_coupon", "apply_coupon", "add_to_cart", "today"), kind="unit",
             tags=("essential",), description="Coupon validity windows and definition rules."),
    Scenario("unit.pricing.half_up_rounding", pricing_rounding_half_up,
             ("cart_summary", "apply_coupon", "add_to_cart", "add_product", "add_coupon"), kind="unit",
             tags=("essential",), description="Half-up rounding of discounts and VAT."),
    Scenario("unit.pricing.vat", vat_applied, ("cart_summary", "add_to_cart"), kind="unit",
             tags=("essential",), description="VAT on subtotal; zero totals for an empty cart."),
    Scenario("integration.checkout.full_purchase", checkout_full_purchase,
             ("checkout", "orders_for", "add_to_cart", "apply_coupon", "cart_summary", "add_coupon", "stock",
              "register", "login", "add_product"), kind="integration", tags=("essential",),
             description="Purchase with coupon, stock update, order privacy and cart reset."),
    Scenario("integration.checkout.empty_cart", checkout_empty_cart, ("checkout", "all_orders"),
             kind="integration", tags=("essential",), description="Checkout with an empty cart is rejected."),
    Scenario("integration.checkout.stock_changed", checkout_stock_changed,
             ("checkout", "add_to_cart", "stock", "all_orders", "cart_summary"), kind="integration",
             tags=("essential", "integrity"), description="Stock taken by another customer blocks checkout."),
    Scenario("integration.checkout.payment_failure_atomic", checkout_payment_failure_is_atomic,
             ("checkout", "add_to_cart", "cart_summary", "stock", "all_orders"), kind="integration",
             tags=("integrity", "essential"), description="Gateway failure leaves all state unchanged."),
    Scenario("integration.checkout.payment_declined", checkout_payment_declined,
             ("checkout", "add_to_cart", "stock", "all_orders"), kind="integration",
             tags=("integrity", "essential"), description="Declined payment leaves all state unchanged."),
    Scenario("integration.checkout.transient_retry", checkout_recovers_after_transient_failure,
             ("checkout", "add_to_cart", "stock", "all_orders"), kind="integration", tags=("integrity",),
             description="Retry after a transient gateway failure decrements stock exactly once."),
    Scenario("integration.checkout.flaky_gateway", flaky_gateway_keeps_inventory_consistent,
             ("checkout", "add_to_cart", "stock", "all_orders"), kind="integration", tags=("integrity",),
             description="Seeded flaky gateway over many attempts keeps inventory conserved."),
    Scenario("integration.catalogue.reflects_sales", catalogue_reflects_sales,
             ("list_products", "checkout", "add_to_cart"), kind="integration",
             description="Catalogue stock reflects completed sales."),
    Scenario("e2e.storefront.journey", storefront_journey,
             ("register", "login", "list_products", "add_to_cart", "apply_coupon", "cart_summary", "checkout",
              "orders_for", "logout", "add_product", "add_coupon"), kind="e2e", tags=("essential",),
             description="Register, browse, buy with a coupon, view history, log out."),
    Scenario("property.pricing.oracle", property_pricing_oracle,
             ("cart_summary", "add_to_cart", "remove_from_cart", "apply_coupon", "add_coupon", "add_product",
              "login", "register"), kind="property", tags=("essential",), timeout_s=60.0,
             description="Pricing matches an independent integer oracle over 206 generated cases."),
    Scenario("fuzz.untrusted_inputs", fuzz_untrusted_inputs,
             ("register", "login", "logout", "add_to_cart", "remove_from_cart", "apply_coupon", "add_product",
              "add_coupon", "cart_summary", "checkout", "list_products", "orders_for", "stock", "price"),
             kind="fuzz", tags=("security",), timeout_s=120.0,
             description="300 hostile or random inputs; only domain errors are acceptable."),
    *[make_simulation(name) for name in PERSONALITIES],
    Scenario("stress.sequential_load", stress_many_checkouts,
             ("register", "login", "add_to_cart", "checkout", "stock", "all_orders", "add_product"),
             kind="stress", tags=("integrity",), timeout_s=120.0,
             description="25 customers buy in sequence; stock must be conserved."),
)
