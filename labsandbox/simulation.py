"""Autonomous user simulation: virtual users with testing personalities.

Virtual users are scripted testing profiles, not people. Each step picks a
random session, chooses an action from the personality's weights, sometimes
injects invalid or boundary inputs, sometimes repeats an action, and then checks
data-integrity invariants. All randomness comes from the scenario's seeded rng,
so every simulation can be replayed exactly.
"""

from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass
from datetime import date
from types import ModuleType
from typing import Any

from labsandbox.observer import Observer

ACTIONS = ("register", "login", "browse", "add_to_cart", "remove_from_cart", "apply_coupon", "checkout", "logout")

CATALOGUE = (
    ("SKU-TSHIRT", "T-shirt", 1999, 40),
    ("SKU-MUG", "Mug", 1005, 25),
    ("SKU-BOOK", "Book", 2450, 10),
    ("SKU-CAP", "Cap", 799, 5),
    ("SKU-SOCKS", "Socks", 350, 0),  # deliberately out of stock
)
COUPONS = (
    ("SAVE10", 10, None),
    ("LAUNCH15", 15, date(2027, 12, 31)),
    ("SUMMER25", 25, date(2026, 8, 31)),  # expired relative to the simulation date
)
SIM_TODAY = date(2026, 12, 25)


@dataclass(frozen=True)
class Personality:
    name: str
    description: str
    weights: tuple[tuple[str, float], ...]
    invalid_rate: float
    boundary_rate: float
    repeat_rate: float
    sessions: int
    steps: int


def _weights(**overrides: float) -> tuple[tuple[str, float], ...]:
    base = {"register": 1, "login": 2, "browse": 2, "add_to_cart": 4, "remove_from_cart": 1,
            "apply_coupon": 1, "checkout": 2, "logout": 0.5}
    base.update(overrides)
    return tuple((a, float(base[a])) for a in ACTIONS)


PERSONALITIES: dict[str, Personality] = {p.name: p for p in (
    Personality("normal", "Typical shopper: browses, buys, sometimes uses a coupon.",
                _weights(), 0.02, 0.02, 0.0, 3, 120),
    Personality("inexperienced", "Makes frequent mistakes and retries logins.",
                _weights(login=4, register=2, checkout=1), 0.15, 0.05, 0.05, 2, 120),
    Personality("advanced", "Several sessions, coupons and removals.",
                _weights(apply_coupon=3, remove_from_cart=2, add_to_cart=5), 0.02, 0.05, 0.0, 5, 160),
    Personality("rapid", "Fires repeated actions without pausing.",
                _weights(add_to_cart=6, browse=4), 0.03, 0.02, 0.5, 4, 160),
    Personality("unpredictable", "Random action mix including logouts and removals.",
                tuple((a, 1.0) for a in ACTIONS), 0.25, 0.2, 0.2, 4, 160),
    Personality("edge_case", "Boundary values for usernames, quantities and passwords.",
                _weights(register=3, add_to_cart=5), 0.1, 0.8, 0.05, 2, 120),
    Personality("invalid_input", "Mostly malformed input.",
                _weights(), 0.8, 0.1, 0.05, 2, 120),
    Personality("stress", "High volume with many concurrent sessions.",
                _weights(register=2, login=3, checkout=3), 0.05, 0.1, 0.3, 10, 400),
)}


class VirtualUser:
    """One simulated customer session with its own credentials and token."""

    def __init__(self, name: str, rng: random.Random, personality: Personality,
                 skus: list[str], coupon_codes: list[str]) -> None:
        self.name = name
        self._rng = rng
        self._personality = personality
        self._skus = skus
        self._coupons = coupon_codes
        self.username = f"{name}_{rng.randrange(10**6):06d}"
        self.password = f"pw-{rng.randrange(10**9):09d}"
        self.token: str | None = None

    def choose_action(self) -> str:
        actions, weights = zip(*self._personality.weights)
        return self._rng.choices(actions, weights=weights, k=1)[0]

    def build(self, action: str) -> tuple[str, tuple[Any, ...]]:
        """Return (method name, args) for the action, with personality-driven input variation."""
        p, rng = self._personality, self._rng
        invalid = rng.random() < p.invalid_rate
        boundary = rng.random() < p.boundary_rate
        token = self.token if self.token is not None and not invalid else "bogus-session-token"
        sku = rng.choice(self._skus)
        if action == "register":
            if invalid:
                return "register", (self.username, "short")
            if boundary:
                return "register", ("ab", self.password)
            return "register", (self.username, self.password)
        if action == "login":
            return "login", (self.username, "wrong-password-value" if invalid else self.password)
        if action == "browse":
            return "list_products", ()
        if action == "add_to_cart":
            if invalid:
                qty: Any = rng.choice([-1, 1.5, "2", True, 0])
            elif boundary:
                qty = rng.choice([1, 100, 101])
            else:
                qty = rng.choice([1, 1, 2, 3])
            return "add_to_cart", (token, sku, qty)
        if action == "remove_from_cart":
            return "remove_from_cart", (token, sku)
        if action == "apply_coupon":
            code = "NOT-A-COUPON" if invalid else rng.choice(self._coupons)
            return "apply_coupon", (token, code)
        if action == "checkout":
            return "checkout", (token,)
        if action == "logout":
            return "logout", (token,)
        raise ValueError(f"unknown action {action!r}")  # programming error in the simulator

    def absorb(self, action: str, result: Any) -> None:
        """Update session state after a successful call."""
        if action == "login":
            self.token = result
        elif action == "logout":
            self.token = None
        # register and checkout do not change the session token.


class Simulation:
    """Runs virtual users against a fresh application instance and checks invariants after every step."""

    def __init__(self, module: ModuleType, rng: random.Random, obs: Observer, *,
                 app_class_name: str = "Shop") -> None:
        self.module = module
        self.rng = rng
        self.obs = obs
        self.shop = getattr(module, app_class_name)(today=SIM_TODAY)
        self.initial_stock: dict[str, int] = {}
        for sku, name, price, stock in CATALOGUE:
            self.shop.add_product(sku, name, price, stock)
            self.initial_stock[sku] = stock
        for code, percent, expires in COUPONS:
            self.shop.add_coupon(code, percent, expires)
        self.skus = [sku for sku, *_ in CATALOGUE]
        self.coupon_codes = [code for code, *_ in COUPONS]

    def run(self, personality: Personality) -> Counter:
        counters: Counter = Counter()
        users = [VirtualUser(f"v{i}", self.rng, personality, self.skus, self.coupon_codes)
                 for i in range(personality.sessions)]
        self.obs.event("simulation_start", personality=personality.name, sessions=len(users),
                       steps=personality.steps)
        for step in range(personality.steps):
            user = self.rng.choice(users)
            action = user.choose_action()
            repeats = 2 if self.rng.random() < personality.repeat_rate else 1
            for _ in range(repeats):
                self._perform(user, action, counters)
            self.check_invariants(step)
        self.obs.event("simulation_end", personality=personality.name, **dict(counters))
        return counters

    def _perform(self, user: VirtualUser, action: str, counters: Counter) -> None:
        method, args = user.build(action)
        try:
            result = getattr(self.shop, method)(*args)
        except self.module.ShopError as exc:
            counters["rejected"] += 1
            self.obs.event("action_rejected", user=user.name, action=action, error=type(exc).__name__)
            return
        # Any other exception propagates: it is a crash and fails the scenario.
        counters["accepted"] += 1
        if action == "checkout":
            self.obs.event("action_ok", user=user.name, action=action, total_cents=result.total_cents)
        else:
            self.obs.event("action_ok", user=user.name, action=action)
        user.absorb(action, result)

    def invariant_violations(self) -> list[str]:
        violations: list[str] = []
        orders = self.shop.all_orders()
        for sku, initial in self.initial_stock.items():
            stock = self.shop.stock(sku)
            sold = sum(order.quantity(sku) for order in orders)
            if stock < 0:
                violations.append(f"negative stock for {sku}: {stock}")
            if initial - stock != sold:
                violations.append(f"inventory mismatch for {sku}: initial={initial} stock={stock} sold={sold}")
        for order in orders:
            expected_total = order.subtotal_cents - order.discount_cents + order.tax_cents
            if order.total_cents != expected_total or min(order.subtotal_cents, order.discount_cents,
                                                          order.tax_cents, order.total_cents) < 0:
                violations.append(f"order {order.order_id} totals inconsistent")
        return violations

    def check_invariants(self, step: int) -> None:
        violations = self.invariant_violations()
        self.obs.check(not violations, "data integrity invariant violated", step=step, violations=violations)
