"""Scenario runner: seeded, time-limited execution with full observation.

Each scenario runs in a worker thread so that a hung scenario is reported as a
timeout instead of blocking the whole laboratory. Python cannot forcibly stop a
thread, so a timed-out worker is abandoned as a daemon thread. This is recorded
in the result trace and disclosed in the documentation.
"""

from __future__ import annotations

import hashlib
import random
import secrets
import threading
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timezone
from types import ModuleType
from typing import Callable, Iterable

from labsandbox.model import Context, Scenario, ScenarioResult
from labsandbox.observer import CheckFailed, Observer
from labsandbox.registry import FeatureRegistry
from labsandbox.store import Store
from labsandbox.triage import severity_for


class RunnerError(Exception):
    """The runner cannot execute a scenario at all (configuration problem)."""


def derive_seed(run_seed: int, scenario_id: str, iteration: int) -> int:
    """Deterministic per-scenario, per-iteration seed."""
    digest = hashlib.sha256(f"{run_seed}:{scenario_id}:{iteration}".encode("utf-8")).digest()
    # 63 bits keeps the value within SQLite's signed INTEGER range.
    return int.from_bytes(digest[:8], "big") >> 1


def new_run_id() -> str:
    return f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{secrets.token_hex(3)}"


@dataclass
class RunSummary:
    run_id: str
    kind: str
    mutant: str | None
    results: list[ScenarioResult] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        counts = {status: 0 for status in ("pass", "fail", "error", "timeout", "inconclusive")}
        for result in self.results:
            counts[result.status] += 1
        counts["total"] = len(self.results)
        return counts

    @property
    def passed(self) -> bool:
        """A run passes only if it executed something and every execution passed."""
        return bool(self.results) and all(r.passed for r in self.results)

    def failures(self) -> list[ScenarioResult]:
        return [r for r in self.results if not r.passed]


class Runner:
    def __init__(self, *, registry: FeatureRegistry, app_class_name: str = "Shop", project: str = "",
                 store: Store | None = None) -> None:
        self.registry = registry
        self.app_class_name = app_class_name
        self.project = project
        self.store = store

    def run_suite(self, scenarios: Iterable[Scenario], module: ModuleType, *, run_seed: int = 0,
                  mutant: str | None = None, kind: str = "baseline",
                  select: Callable[[Scenario], bool] | None = None) -> RunSummary:
        run_id = new_run_id()
        summary = RunSummary(run_id=run_id, kind=kind, mutant=mutant)
        if self.store is not None:
            self.store.start_run(run_id, project=self.project, seed=run_seed, mutant=mutant, kind=kind)
        for scenario in scenarios:
            if select is not None and not select(scenario):
                continue
            for iteration in range(scenario.repeats):
                seed = derive_seed(run_seed, scenario.id, iteration)
                result = self.run_one(scenario, module, seed=seed, iteration=iteration,
                                      mutant=mutant, run_id=run_id)
                summary.results.append(result)
                if self.store is not None:
                    result.result_id = self.store.record_result(result)
                    if not result.passed and kind != "canary":
                        self.store.record_failure(result, severity_for(result.status, scenario.tags,
                                                                       scenario.kind))
        if self.store is not None:
            self.store.finish_run(run_id, summary.counts(), summary.passed)
        return summary

    def run_one(self, scenario: Scenario, module: ModuleType, *, seed: int, iteration: int = 0,
                mutant: str | None = None, run_id: str = "adhoc") -> ScenarioResult:
        app_class = getattr(module, self.app_class_name, None)
        if app_class is None:
            raise RunnerError(f"module has no class {self.app_class_name!r}")
        obs = Observer()
        ctx = Context(module=module, app_class=app_class, seed=seed, rng=random.Random(seed), obs=obs)
        outcome: dict[str, object] = {"raw": None, "exc": None}

        def target() -> None:
            try:
                scenario.func(ctx)
                outcome["raw"] = "ok"
            except CheckFailed as exc:
                outcome["raw"] = "fail"
                outcome["exc"] = exc
            except Exception as exc:  # crash: any non-expectation exception is a defect
                outcome["raw"] = "error"
                outcome["exc"] = exc
                obs.event("exception", error=type(exc).__name__, message=str(exc),
                          location=_last_frame(exc))

        worker = threading.Thread(target=target, name=f"scenario-{scenario.id}", daemon=True)
        started = time.perf_counter()
        worker.start()
        worker.join(scenario.timeout_s)
        duration_ms = (time.perf_counter() - started) * 1000.0

        error_type: str | None = None
        error_message: str | None = None
        if worker.is_alive():
            status = "timeout"
            error_type = "TimeoutError"
            error_message = f"scenario exceeded {scenario.timeout_s}s; worker abandoned"
            obs.event("timeout", limit_s=scenario.timeout_s)
        elif outcome["raw"] == "ok":
            if obs.checks_passed == 0:
                status = "inconclusive"
                error_message = "scenario completed without making any expectation"
                obs.event("inconclusive", reason=error_message)
            else:
                status = "pass"
        elif outcome["raw"] == "fail":
            status = "fail"
            error_type = "CheckFailed"
            error_message = str(outcome["exc"])
        else:
            status = "error"
            exc = outcome["exc"]
            error_type = type(exc).__name__
            error_message = str(exc)

        return ScenarioResult(
            run_id=run_id,
            scenario_id=scenario.id,
            iteration=iteration,
            seed=seed,
            mutant=mutant,
            status=status,
            duration_ms=round(duration_ms, 3),
            checks=obs.checks_passed,
            features=scenario.features,
            kind=scenario.kind,
            tags=scenario.tags,
            error_type=error_type,
            error_message=error_message,
            trace=obs.events,
        )


def _last_frame(exc: BaseException) -> str:
    frames = traceback.extract_tb(exc.__traceback__)
    if not frames:
        return "unknown"
    last = frames[-1]
    return f"{last.filename.rsplit('/', 1)[-1]}:{last.lineno} in {last.name}"
