"""Demo online shop: the system under test for the autonomous laboratory.

Design notes
- Money is integer cents everywhere. Percentages use ROUND_HALF_UP
  (10% of 1005 cents is 101 cents).
- Passwords are stored only as PBKDF2-HMAC-SHA256 digests with a per-user salt.
- Checkout is atomic: stock is decremented and an order is created only after
  the payment callable has approved the charge.
- Every expected rejection raises a ShopError subclass. Anything else is a bug.
"""

from __future__ import annotations

import decimal
import hashlib
import hmac
import itertools
import re
import secrets
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Callable

VAT_PERCENT = 20
PASSWORD_MIN_LENGTH = 8
MAX_LINE_QTY = 100
PBKDF2_ITERATIONS = 20_000
USERNAME_PATTERN = re.compile(r"[A-Za-z0-9_]{3,32}")
_DUMMY_SALT = b"\x00" * 16


class ShopError(Exception):
    """Base class for expected, user-facing rejections."""


class ValidationError(ShopError):
    """Input failed validation."""


class AuthError(ShopError):
    """Missing, invalid or expired session, or bad credentials."""


class StockError(ShopError):
    """Requested quantity exceeds available stock."""


class CouponError(ShopError):
    """Coupon is unknown or expired."""


class PaymentError(ShopError):
    """Payment was declined or the gateway failed."""


@dataclass
class Product:
    sku: str
    name: str
    price_cents: int
    stock: int


@dataclass(frozen=True)
class Coupon:
    code: str
    percent: int
    expires: date | None = None


@dataclass(frozen=True)
class Order:
    order_id: int
    username: str
    lines: tuple[tuple[str, int], ...]
    subtotal_cents: int
    discount_cents: int
    tax_cents: int
    total_cents: int

    def quantity(self, sku: str) -> int:
        return dict(self.lines).get(sku, 0)


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)


def _percent_of(amount_cents: int, percent: int) -> int:
    """Return amount * percent / 100 rounded half-up to whole cents."""
    value = Decimal(amount_cents) * percent / 100
    return int(value.quantize(Decimal(1), rounding=decimal.ROUND_HALF_UP))


class Shop:
    """In-memory shop. State lives only in this object, so every instance is isolated."""

    def __init__(self, today: date | None = None) -> None:
        self._today = today
        self._products: dict[str, Product] = {}
        self._coupons: dict[str, Coupon] = {}
        self._users: dict[str, tuple[bytes, bytes]] = {}
        self._sessions: dict[str, str] = {}
        self._carts: dict[str, dict[str, int]] = {}
        self._applied_coupon: dict[str, str] = {}
        self._orders: list[Order] = []
        self._order_ids = itertools.count(1)

    def today(self) -> date:
        return self._today if self._today is not None else date.today()

    # ----- catalogue -------------------------------------------------------

    def add_product(self, sku: str, name: str, price_cents: int, stock: int) -> None:
        """Add a product to the catalogue."""
        if not isinstance(sku, str) or not sku.strip():
            raise ValidationError("sku must be a non-empty string")
        if not isinstance(name, str) or not name.strip():
            raise ValidationError("name must be a non-empty string")
        if not _is_int(price_cents) or price_cents < 0:
            raise ValidationError("price_cents must be a non-negative integer")
        if not _is_int(stock) or stock < 0:
            raise ValidationError("stock must be a non-negative integer")
        if sku in self._products:
            raise ValidationError(f"duplicate sku {sku!r}")
        self._products[sku] = Product(sku, name, price_cents, stock)

    def add_coupon(self, code: str, percent: int, expires: date | None = None) -> None:
        """Define a percentage coupon, optionally with an expiry date."""
        if not isinstance(code, str) or not code.strip():
            raise ValidationError("coupon code must be a non-empty string")
        if not _is_int(percent) or not 1 <= percent <= 100:
            raise ValidationError("percent must be an integer between 1 and 100")
        if expires is not None and not isinstance(expires, date):
            raise ValidationError("expires must be a date or None")
        if code in self._coupons:
            raise ValidationError(f"duplicate coupon {code!r}")
        self._coupons[code] = Coupon(code, percent, expires)

    def list_products(self) -> list[tuple[str, str, int, int]]:
        """Return (sku, name, price_cents, stock) tuples sorted by sku."""
        return [
            (p.sku, p.name, p.price_cents, p.stock)
            for p in sorted(self._products.values(), key=lambda p: p.sku)
        ]

    def price(self, sku: str) -> int:
        return self._product(sku).price_cents

    def stock(self, sku: str) -> int:
        return self._product(sku).stock

    def _product(self, sku: object) -> Product:
        if not isinstance(sku, str) or sku not in self._products:
            raise ValidationError(f"unknown sku {sku!r}")
        return self._products[sku]

    # ----- accounts and sessions ------------------------------------------

    def register(self, username: str, password: str) -> None:
        """Create a customer account."""
        if not isinstance(username, str) or not USERNAME_PATTERN.fullmatch(username):
            raise ValidationError("username must be 3-32 letters, digits or underscores")
        if not isinstance(password, str) or len(password) < PASSWORD_MIN_LENGTH:
            raise ValidationError(f"password must be at least {PASSWORD_MIN_LENGTH} characters")
        if username in self._users:
            raise ValidationError("username already taken")
        salt = secrets.token_bytes(16)
        self._users[username] = (salt, _hash_password(password, salt))

    def login(self, username: str, password: str) -> str:
        """Return a session token for valid credentials."""
        record = self._users.get(username) if isinstance(username, str) else None
        if record is None:
            # Hash anyway so unknown users are not distinguishable by response time.
            _hash_password(str(password), _DUMMY_SALT)
            raise AuthError("invalid credentials")
        salt, digest = record
        if not isinstance(password, str) or not hmac.compare_digest(_hash_password(password, salt), digest):
            raise AuthError("invalid credentials")
        token = secrets.token_urlsafe(24)
        self._sessions[token] = username
        return token

    def logout(self, token: str) -> None:
        """End a session. The token becomes invalid immediately."""
        self._user_for(token)
        del self._sessions[token]

    def _user_for(self, token: object) -> str:
        user = self._sessions.get(token) if isinstance(token, str) else None
        if user is None:
            raise AuthError("not logged in")
        return user

    # ----- cart ------------------------------------------------------------

    def add_to_cart(self, token: str, sku: str, qty: int) -> None:
        """Add qty units of sku to the caller's cart if stock allows."""
        user = self._user_for(token)
        product = self._product(sku)
        if not _is_int(qty) or qty <= 0 or qty > MAX_LINE_QTY:
            raise ValidationError(f"quantity must be an integer between 1 and {MAX_LINE_QTY}")
        cart = self._carts.setdefault(user, {})
        wanted = cart.get(sku, 0) + qty
        if wanted > product.stock:
            raise StockError(f"only {product.stock} of {sku!r} in stock")
        cart[sku] = wanted

    def remove_from_cart(self, token: str, sku: str) -> None:
        """Remove a line from the caller's cart."""
        user = self._user_for(token)
        cart = self._carts.get(user, {})
        if not isinstance(sku, str) or sku not in cart:
            raise ValidationError(f"{sku!r} is not in the cart")
        del cart[sku]

    def apply_coupon(self, token: str, code: str) -> None:
        """Apply a coupon to the caller's cart."""
        user = self._user_for(token)
        coupon = self._coupons.get(code) if isinstance(code, str) else None
        if coupon is None:
            raise CouponError("unknown coupon")
        if coupon.expires is not None and self.today() > coupon.expires:
            raise CouponError("coupon has expired")
        self._applied_coupon[user] = coupon.code

    def cart_summary(self, token: str) -> dict[str, int]:
        """Return subtotal, discount, tax and total in integer cents."""
        user = self._user_for(token)
        cart = self._carts.get(user, {})
        subtotal = sum(self._products[sku].price_cents * qty for sku, qty in cart.items())
        discount = 0
        code = self._applied_coupon.get(user)
        if code is not None:
            discount = _percent_of(subtotal, self._coupons[code].percent)
        taxable = subtotal - discount
        tax = _percent_of(taxable, VAT_PERCENT)
        return {
            "subtotal_cents": subtotal,
            "discount_cents": discount,
            "tax_cents": tax,
            "total_cents": taxable + tax,
        }

    # ----- checkout and orders --------------------------------------------

    def checkout(self, token: str, payment: Callable[[int], bool] | None = None) -> Order:
        """Turn the caller's cart into an order.

        payment, if given, receives the total in cents and must return True to
        approve. Stock is only decremented after approval, so a declined or failed
        payment leaves all state unchanged.
        """
        user = self._user_for(token)
        cart = dict(self._carts.get(user, {}))
        if not cart:
            raise ValidationError("cart is empty")
        for sku, qty in cart.items():
            if qty > self._products[sku].stock:
                raise StockError(f"{sku!r} no longer has enough stock")
        summary = self.cart_summary(token)
        if payment is not None:
            try:
                approved = payment(summary["total_cents"])
            except Exception as exc:
                raise PaymentError("payment gateway failed") from exc
            if approved is not True:
                raise PaymentError("payment declined")
        # Commit: every state change happens after the payment has been approved.
        for sku, qty in cart.items():
            self._products[sku].stock -= qty
        order = Order(
            order_id=next(self._order_ids),
            username=user,
            lines=tuple(sorted(cart.items())),
            subtotal_cents=summary["subtotal_cents"],
            discount_cents=summary["discount_cents"],
            tax_cents=summary["tax_cents"],
            total_cents=summary["total_cents"],
        )
        self._orders.append(order)
        self._carts[user] = {}
        self._applied_coupon.pop(user, None)
        return order

    def orders_for(self, token: str) -> list[Order]:
        """Return the caller's orders, oldest first."""
        user = self._user_for(token)
        return [o for o in self._orders if o.username == user]

    def all_orders(self) -> list[Order]:
        """Return every order (administrative view used by integrity checks)."""
        return list(self._orders)
