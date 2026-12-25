"""Repair workflow: reproduce -> triage -> checkpoint -> candidate fix -> verify.

Honest scope: the candidate fix is produced by reversing a known defect's
mutation operator, so this workflow verifies known repairs. It does not invent
fixes for unknown defects; for those, the workflow stops after reproduction and
triage and reports the failing scenarios as the next input for a human or a
more capable repair agent.

The repository file is never overwritten. Each attempt writes a checkpoint
directory (broken, original and candidate sources) and a unified-diff patch.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from pathlib import Path

from labsandbox.adapters import Lab
from labsandbox.faults import MutationOperator, apply_mutation, load_module_from_source, revert_mutation
from labsandbox.mutation import run_mutant_suite
from labsandbox.triage import fingerprint


@dataclass
class RepairOutcome:
    mutant: str
    reproduced: bool
    failing_scenarios: list[str] = field(default_factory=list)
    fix_verified: bool = False
    regressions: list[str] = field(default_factory=list)
    bug_fingerprints: list[str] = field(default_factory=list)
    checkpoint_dir: str | None = None
    patch_path: str | None = None
    notes: list[str] = field(default_factory=list)


def repair_mutant(lab: Lab, op: MutationOperator, *, workspace: Path, patch_dir: Path,
                  run_seed: int = 0) -> RepairOutcome:
    outcome = RepairOutcome(mutant=op.name, reproduced=False)
    store = lab.runner.store  # bug records are written by the runner

    # 1. Reproduce: run the full suite against the defective code.
    broken_summary = run_mutant_suite(lab, op, run_seed=run_seed)
    failures = broken_summary.failures()
    if not failures:
        outcome.notes.append("defect not detected: no scenario failed, so there is nothing to repair")
        return outcome
    outcome.reproduced = True
    outcome.failing_scenarios = sorted({r.scenario_id for r in failures})

    # 2. Triage: the runner has already stored one bug per distinct failure fingerprint.
    outcome.bug_fingerprints = sorted({
        fingerprint(mutant=r.mutant, scenario_id=r.scenario_id, status=r.status,
                    error_type=r.error_type, message=r.error_message)
        for r in failures
    })

    # 3. Checkpoint: keep recoverable copies before anything else happens.
    broken_source = apply_mutation(lab.source, op)
    checkpoint = workspace / op.name
    checkpoint.mkdir(parents=True, exist_ok=True)
    (checkpoint / "shop.original.py").write_text(lab.source, encoding="utf-8")
    (checkpoint / "shop.broken.py").write_text(broken_source, encoding="utf-8")
    outcome.checkpoint_dir = str(checkpoint)

    # 4. Candidate fix: reverse the known defect.
    candidate = revert_mutation(broken_source, op)
    (checkpoint / "shop.candidate.py").write_text(candidate, encoding="utf-8")

    # 5. Verify: full suite against the candidate, plus confirmation that the originally failing scenarios pass.
    candidate_module = load_module_from_source(candidate, filename=f"<candidate {op.name}>")
    verify = lab.runner.run_suite(lab.adapter.scenarios, candidate_module, run_seed=run_seed, kind="repair")
    outcome.regressions = sorted({r.scenario_id for r in verify.failures()})
    still_failing = sorted(set(outcome.failing_scenarios) & set(outcome.regressions))
    outcome.fix_verified = verify.passed and not still_failing
    if still_failing:
        outcome.notes.append(f"originally failing scenarios still fail: {still_failing}")

    if outcome.fix_verified:
        patch = "".join(difflib.unified_diff(
            broken_source.splitlines(keepends=True), candidate.splitlines(keepends=True),
            f"a/{lab.adapter.source_path}", f"b/{lab.adapter.source_path}"))
        patch_dir.mkdir(parents=True, exist_ok=True)
        patch_file = patch_dir / f"{op.name}.patch"
        patch_file.write_text(patch, encoding="utf-8")
        outcome.patch_path = str(patch_file)
        if store is not None:
            for fp in outcome.bug_fingerprints:
                store.set_bug_status(fp, "verified_fixed", root_cause=op.description, fix_note=str(patch_file))
    else:
        outcome.notes.append("candidate fix rejected; bug remains open")
    return outcome
