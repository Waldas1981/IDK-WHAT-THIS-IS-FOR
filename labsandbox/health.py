"""Health gate: verifies the laboratory before it is trusted with a test cycle.

Checks: scenario/feature wiring, registry structure, the application class,
store integrity and the canary scenarios. A failing health gate means results
from the cycle must not be treated as evidence.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import ModuleType
from typing import Sequence

from labsandbox.model import Scenario
from labsandbox.registry import FeatureRegistry
from labsandbox.runner import Runner
from labsandbox.selfcheck import CANARIES
from labsandbox.store import Store


@dataclass
class HealthReport:
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    canaries: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.problems


def check_health(*, runner: Runner, registry: FeatureRegistry, scenarios: Sequence[Scenario],
                 module: ModuleType, store: Store | None = None) -> HealthReport:
    report = HealthReport()

    if not scenarios:
        report.problems.append("no scenarios registered: nothing would be tested")

    seen: set[str] = set()
    for scenario in scenarios:
        if scenario.id in seen:
            report.problems.append(f"duplicate scenario id {scenario.id!r}")
        seen.add(scenario.id)
        for feature in scenario.features:
            if feature not in registry:
                report.problems.append(f"scenario {scenario.id} targets unregistered feature {feature!r}")
            elif scenario.id not in registry.get(feature).scenarios:
                report.problems.append(f"scenario {scenario.id} is not linked to feature {feature!r}")

    if not hasattr(module, runner.app_class_name):
        report.problems.append(f"application module has no class {runner.app_class_name!r}")

    reg_problems, reg_warnings = registry.validate()
    report.problems.extend(reg_problems)
    report.warnings.extend(reg_warnings)

    if store is not None and not store.integrity_check():
        report.problems.append("results database failed PRAGMA integrity_check")

    for canary, expected in CANARIES:
        result = runner.run_one(canary, module, seed=0, run_id="health")
        report.canaries[canary.id] = result.status
        if result.status != expected:
            report.problems.append(
                f"observation engine failed canary {canary.id}: expected {expected}, got {result.status}")
    return report
