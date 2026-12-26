"""Mutation testing: does the suite detect deliberately introduced defects?

A mutant is killed when the mutated application fails at least one scenario
that passes on the unmutated baseline. Scenarios that already fail on the
baseline are excluded, so pre-existing defects cannot inflate the score.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from labsandbox.adapters import Lab
from labsandbox.faults import MutationError, MutationOperator, apply_mutation, load_module_from_source
from labsandbox.runner import RunSummary


@dataclass
class MutantOutcome:
    operator: MutationOperator
    applied: bool
    killed: bool = False
    failing_scenarios: list[str] = field(default_factory=list)
    run_id: str | None = None
    note: str = ""


@dataclass
class MutationReport:
    baseline_run_id: str
    baseline_failures: list[str]
    outcomes: list[MutantOutcome]

    @property
    def valid_mutants(self) -> list[MutantOutcome]:
        return [o for o in self.outcomes if o.applied]

    @property
    def killed(self) -> list[MutantOutcome]:
        return [o for o in self.valid_mutants if o.killed]

    @property
    def score(self) -> float:
        valid = self.valid_mutants
        return round(100.0 * len(self.killed) / len(valid), 1) if valid else 0.0


def run_mutation_testing(lab: Lab, *, run_seed: int = 0) -> MutationReport:
    baseline = lab.runner.run_suite(lab.adapter.scenarios, lab.module, source=lab.source, run_seed=run_seed,
                                    kind="baseline")
    baseline_failures = {r.scenario_id for r in baseline.failures()}
    outcomes: list[MutantOutcome] = []
    for op in lab.adapter.mutation_operators:
        try:
            mutated = apply_mutation(lab.source, op)
        except MutationError as exc:
            outcomes.append(MutantOutcome(operator=op, applied=False, note=str(exc)))
            continue
        module = load_module_from_source(mutated, filename=f"<mutant {op.name}>")
        summary = lab.runner.run_suite(lab.adapter.scenarios, module, source=mutated, run_seed=run_seed,
                                       mutant=op.name, kind="mutation")
        new_failures = sorted({r.scenario_id for r in summary.failures()} - baseline_failures)
        outcomes.append(MutantOutcome(operator=op, applied=True, killed=bool(new_failures),
                                      failing_scenarios=new_failures, run_id=summary.run_id))
    return MutationReport(baseline_run_id=baseline.run_id, baseline_failures=sorted(baseline_failures),
                          outcomes=outcomes)


def run_mutant_suite(lab: Lab, op: MutationOperator, *, run_seed: int = 0) -> RunSummary:
    """Run the full suite against a single mutant (used by the repair workflow)."""
    mutated = apply_mutation(lab.source, op)
    module = load_module_from_source(mutated, filename=f"<mutant {op.name}>")
    return lab.runner.run_suite(lab.adapter.scenarios, module, source=mutated, run_seed=run_seed,
                                mutant=op.name, kind="mutation")
