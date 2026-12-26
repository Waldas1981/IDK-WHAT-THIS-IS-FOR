"""Fault injection, mutation operators and in-memory module loading.

FaultInjector wraps a dependency (for example a payment gateway) so a scenario
can make it fail, return a declined result, or respond slowly, in a controlled
and reproducible way.

MutationOperator describes one deliberate defect as an exact source-text
replacement. Each operator must match exactly once, so mutants are precise.
"""

from __future__ import annotations

import itertools
import random
import sys
import time
from dataclasses import dataclass
from types import ModuleType
from typing import Any, Callable

FAULT_MODES = ("ok", "raise", "fail_first_n", "flaky", "slow")
_module_ids = itertools.count(1)


class FaultInjector:
    """Callable test double whose behaviour is controlled by a fault mode."""

    def __init__(self, mode: str = "ok", *, value: Any = True, exc: type[BaseException] = ConnectionError,
                 fail_count: int = 1, failure_rate: float = 0.5, delay_s: float = 0.0,
                 rng: random.Random | None = None, sleep: Callable[[float], None] = time.sleep) -> None:
        if mode not in FAULT_MODES:
            raise ValueError(f"unknown fault mode {mode!r}; expected one of {FAULT_MODES}")
        if mode == "flaky" and rng is None:
            raise ValueError("flaky mode requires a seeded rng so failures are reproducible")
        self.mode = mode
        self.value = value
        self.exc = exc
        self.fail_count = fail_count
        self.failure_rate = failure_rate
        self.delay_s = delay_s
        self.rng = rng
        self.sleep = sleep
        self.calls = 0
        self.failures = 0

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.calls += 1
        if self.mode == "raise" or (self.mode == "fail_first_n" and self.calls <= self.fail_count) or (
                self.mode == "flaky" and self.rng is not None and self.rng.random() < self.failure_rate):
            self.failures += 1
            raise self.exc("injected fault")
        if self.mode == "slow":
            self.sleep(self.delay_s)
        return self.value


class MutationError(Exception):
    """A mutation operator could not be applied cleanly."""


@dataclass(frozen=True)
class MutationOperator:
    name: str
    description: str
    defect_class: str  # logic | validation | integrity | security | crash
    old: str
    new: str


def apply_mutation(source: str, op: MutationOperator) -> str:
    count = source.count(op.old)
    if count != 1:
        raise MutationError(f"{op.name}: expected exactly one match, found {count}")
    return source.replace(op.old, op.new, 1)


def revert_mutation(source: str, op: MutationOperator) -> str:
    count = source.count(op.new)
    if count != 1:
        raise MutationError(f"{op.name}: cannot revert, replacement found {count} times")
    return source.replace(op.new, op.old, 1)


def load_module_from_source(source: str, *, filename: str = "<lab>") -> ModuleType:
    """Execute source as a fresh module without touching the on-disk file.

    The module is registered in sys.modules only while it executes, because
    dataclasses look it up during class creation.
    """
    name = f"_lab_module_{next(_module_ids)}"
    module = ModuleType(name)
    module.__file__ = filename
    sys.modules[name] = module
    try:
        exec(compile(source, filename, "exec"), module.__dict__)  # noqa: S102 - trusted, project-local source
    finally:
        sys.modules.pop(name, None)
    return module
