"""Observation engine: expectations, event traces and secret redaction.

A failed expectation raises CheckFailed (a test *failure*). Any other exception
escaping a scenario is a crash (a test *error*). The runner treats the two
differently so that crashes are never mistaken for ordinary assertion failures.
"""

from __future__ import annotations

from typing import Any, Callable

SENSITIVE_KEYS = frozenset({"password", "token", "secret", "card", "cvv", "api_key", "authorization"})
REDACTED = "***REDACTED***"
_PRIMITIVES = (str, int, float, bool, type(None))


class CheckFailed(AssertionError):
    """A scenario expectation was not met. This is a test failure, not a crash."""


def redact(value: Any, key: str | None = None) -> Any:
    """Return a copy of value that is safe to persist in traces and databases."""
    if key is not None and key.lower() in SENSITIVE_KEYS:
        return REDACTED
    if isinstance(value, dict):
        return {str(k): redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, _PRIMITIVES):
        return value
    # Arbitrary objects can carry secrets in their repr, so only the type name is kept.
    return f"<{type(value).__name__}>"


class Observer:
    """Collects an ordered, redacted event trace and counts expectations."""

    def __init__(self) -> None:
        self._events: list[dict[str, Any]] = []
        self._checks_passed = 0
        self._checks_failed = 0

    @property
    def events(self) -> list[dict[str, Any]]:
        return [dict(e) for e in self._events]

    @property
    def checks_passed(self) -> int:
        return self._checks_passed

    @property
    def checks_failed(self) -> int:
        return self._checks_failed

    def event(self, kind: str, **data: Any) -> None:
        self._events.append({"seq": len(self._events), "kind": kind, "data": redact(data)})

    def check(self, condition: bool, message: str, **details: Any) -> None:
        if condition:
            self._checks_passed += 1
            self.event("check_passed", message=message)
            return
        self._checks_failed += 1
        self.event("check_failed", message=message, details=details)
        raise CheckFailed(message)

    def expect_equal(self, actual: Any, expected: Any, label: str) -> None:
        self.check(actual == expected, f"{label}: expected {expected!r}, got {actual!r}",
                   label=label, expected=expected, actual=actual)

    def expect_raises(self, exc_type: type[BaseException], func: Callable[..., Any], *args: Any,
                      **kwargs: Any) -> BaseException:
        """Call func and require that it raises exc_type. Other exceptions propagate as crashes."""
        try:
            func(*args, **kwargs)
        except exc_type as exc:
            self._checks_passed += 1
            self.event("expected_error", error=type(exc).__name__, message=str(exc))
            return exc
        self.check(False, f"expected {exc_type.__name__} to be raised", callable=getattr(func, "__name__", "?"))
        raise AssertionError("unreachable")  # pragma: no cover - check() always raises here

    def expect_ok(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Call func, record success as a passed expectation and return its result."""
        result = func(*args, **kwargs)
        self._checks_passed += 1
        self.event("call_ok", callable=getattr(func, "__name__", "?"))
        return result
