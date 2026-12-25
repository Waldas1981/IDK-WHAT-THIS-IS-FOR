"""Core data types: scenarios, execution context and results."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from types import ModuleType
from typing import Any, Callable

from labsandbox.observer import Observer

KINDS = ("unit", "integration", "e2e", "simulation", "property", "fuzz", "stress", "canary")
STATUSES = ("pass", "fail", "error", "timeout", "inconclusive")


@dataclass
class Scenario:
    """A repeatable test. func receives a Context and must make at least one expectation."""

    id: str
    func: Callable[["Context"], None]
    features: tuple[str, ...]
    kind: str = "unit"
    tags: tuple[str, ...] = ()
    description: str = ""
    timeout_s: float = 10.0
    repeats: int = 1

    def __post_init__(self) -> None:
        if not self.id or any(c.isspace() for c in self.id):
            raise ValueError(f"invalid scenario id {self.id!r}")
        if self.kind not in KINDS:
            raise ValueError(f"scenario {self.id}: unknown kind {self.kind!r}")
        if not self.features:
            raise ValueError(f"scenario {self.id} must target at least one feature")
        if self.timeout_s <= 0:
            raise ValueError(f"scenario {self.id}: timeout must be positive")
        if self.repeats < 1:
            raise ValueError(f"scenario {self.id}: repeats must be >= 1")


@dataclass
class Context:
    """Everything a scenario may use. Randomness must come from rng so runs are reproducible."""

    module: ModuleType
    app_class: type
    seed: int
    rng: random.Random
    obs: Observer = field(default_factory=Observer)

    def check(self, condition: bool, message: str, **details: Any) -> None:
        self.obs.check(condition, message, **details)

    def expect_equal(self, actual: Any, expected: Any, label: str) -> None:
        self.obs.expect_equal(actual, expected, label)

    def expect_raises(self, exc_type: type[BaseException], func: Callable[..., Any], *args: Any,
                      **kwargs: Any) -> BaseException:
        return self.obs.expect_raises(exc_type, func, *args, **kwargs)

    def expect_ok(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        return self.obs.expect_ok(func, *args, **kwargs)

    def event(self, kind: str, **data: Any) -> None:
        self.obs.event(kind, **data)


@dataclass
class ScenarioResult:
    run_id: str
    scenario_id: str
    iteration: int
    seed: int
    status: str
    duration_ms: float
    checks: int
    features: tuple[str, ...]
    kind: str
    tags: tuple[str, ...]
    mutant: str | None = None
    error_type: str | None = None
    error_message: str | None = None
    trace: list[dict[str, Any]] = field(default_factory=list)
    result_id: int | None = None

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(f"unknown status {self.status!r}")

    @property
    def passed(self) -> bool:
        return self.status == "pass"
