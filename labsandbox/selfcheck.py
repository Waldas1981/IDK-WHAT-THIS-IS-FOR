"""Canary scenarios: known-outcome scenarios that prove the observation engine works.

If the laboratory ever reports a canary as passing, the detection machinery is
broken and every other result is untrustworthy. The health gate therefore runs
these before any real testing.
"""

from __future__ import annotations

from labsandbox.model import Scenario

CANARY_FEATURE = "__selfcheck__"


def _must_fail(ctx) -> None:
    ctx.check(False, "canary: deliberate failed expectation")


def _must_error(ctx) -> None:
    raise RuntimeError("canary: deliberate crash")


def _no_expectations(ctx) -> None:
    ctx.event("canary", note="completes without expectations")


def _must_pass(ctx) -> None:
    ctx.expect_equal(1 + 1, 2, "canary arithmetic")


CANARIES: tuple[tuple[Scenario, str], ...] = (
    (Scenario("canary.must_fail", _must_fail, (CANARY_FEATURE,), kind="canary", timeout_s=5), "fail"),
    (Scenario("canary.must_error", _must_error, (CANARY_FEATURE,), kind="canary", timeout_s=5), "error"),
    (Scenario("canary.no_expectations", _no_expectations, (CANARY_FEATURE,), kind="canary", timeout_s=5),
     "inconclusive"),
    (Scenario("canary.must_pass", _must_pass, (CANARY_FEATURE,), kind="canary", timeout_s=5), "pass"),
)
