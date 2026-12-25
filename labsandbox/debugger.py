"""Time-travel debugging: replay recorded executions and compare them with healthy ones.

A replay re-runs a recorded scenario with the exact seed, mutant and kind of
the original execution. Determinism is checked by comparing the redacted event
traces, so a replay that diverges is reported instead of silently accepted.
"""

from __future__ import annotations

import difflib
import json
from dataclasses import dataclass, field
from typing import Any, Callable

from labsandbox.model import Scenario, ScenarioResult
from labsandbox.runner import Runner
from labsandbox.store import Store


class ReplayError(Exception):
    """The recorded execution cannot be replayed (missing record or scenario)."""


@dataclass
class ReplayReport:
    original_id: int
    original_status: str
    replay_status: str
    reproduced: bool
    trace_identical: bool
    differences: list[str] = field(default_factory=list)


def replay(store: Store, runner: Runner, scenarios: dict[str, Scenario], module_for: Callable[[str | None], Any],
           result_id: int) -> ReplayReport:
    record = store.get_result(result_id)
    if record is None:
        raise ReplayError(f"no recorded result with id {result_id}")
    scenario = scenarios.get(record["scenario_id"])
    if scenario is None:
        raise ReplayError(f"scenario {record['scenario_id']!r} is not registered in this project")
    module = module_for(record["mutant"])
    replayed: ScenarioResult = runner.run_one(scenario, module, seed=record["seed"], iteration=record["iteration"],
                                              mutant=record["mutant"], run_id="replay")
    original_trace = json.dumps(record["trace"], sort_keys=True, indent=1).splitlines()
    replay_trace = json.dumps(replayed.trace, sort_keys=True, indent=1).splitlines()
    identical = original_trace == replay_trace
    differences = [] if identical else list(difflib.unified_diff(original_trace, replay_trace,
                                                                 "recorded", "replayed", lineterm=""))
    return ReplayReport(
        original_id=result_id,
        original_status=record["status"],
        replay_status=replayed.status,
        reproduced=replayed.status == record["status"],
        trace_identical=identical,
        differences=differences,
    )


def compare_with_passing(store: Store, result_id: int) -> list[str]:
    """Diff a failing execution's trace against the most recent passing execution of the same scenario."""
    failing = store.get_result(result_id)
    if failing is None:
        raise ReplayError(f"no recorded result with id {result_id}")
    healthy = store.last_passing_result(failing["scenario_id"], mutant=None)
    if healthy is None:
        return [f"no passing baseline execution recorded for {failing['scenario_id']}"]
    left = json.dumps(healthy["trace"], sort_keys=True, indent=1).splitlines()
    right = json.dumps(failing["trace"], sort_keys=True, indent=1).splitlines()
    return list(difflib.unified_diff(left, right, f"passing#{healthy['result_id']}",
                                     f"failing#{result_id}", lineterm=""))
