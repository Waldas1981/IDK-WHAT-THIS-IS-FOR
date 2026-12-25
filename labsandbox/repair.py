"""Autonomous repair: localise by coverage, search generic edits, verify with the suite.

Pipeline for one defective source (the repair never receives the injected
operator or any description of the defect):

1. Reproduce: run the full suite on the broken source with per-line coverage.
2. Localise: spectrum-based fault localisation (Ochiai) ranks executed lines by
   how strongly they correlate with failing scenarios.
3. Search: for the top-ranked lines, try generic edits (relational, boolean,
   arithmetic and constant changes, statement deletion, and copying a statement
   from elsewhere in the same file). Each candidate must parse.
4. Verify: a candidate is accepted only if the FULL suite passes on the
   baseline seed and on a held-out seed. The suite is the only oracle.
5. Checkpoint: the broken, original and accepted sources and a unified diff are
   written to disk. The repository file is never overwritten.

Honest limits:
- An accepted fix is "verified by the suite", not proven correct. It can
  overfit the scenarios. Reports say so.
- Defects outside the edit vocabulary (for example, a missing check that needs
  new code) are usually not repaired; the outcome says "not repaired".
- Evaluation against a known ground truth is done by evaluate_against_truth(),
  which is separate from the repair search.
"""

from __future__ import annotations

import difflib
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from labsandbox.adapters import Lab
from labsandbox.faults import MutationOperator, apply_mutation, load_module_from_source
from labsandbox.model import Scenario
from labsandbox.runner import RunSummary
from labsandbox.triage import fingerprint

HELD_OUT_SEED_OFFSET = 1000
DEFAULT_BUDGET = 3000  # candidate evaluations per defect (rejections usually stop after one scenario)


@dataclass
class Candidate:
    line: int
    edit: str
    source: str
    before: str
    after: str


@dataclass
class RepairOutcome:
    label: str
    reproduced: bool = False
    failing_scenarios: list[str] = field(default_factory=list)
    suspicious_lines: list[tuple[int, float]] = field(default_factory=list)
    candidates_tried: int = 0
    repaired: bool = False
    accepted: Candidate | None = None
    bug_fingerprints: list[str] = field(default_factory=list)
    checkpoint_dir: str | None = None
    patch_path: str | None = None
    notes: list[str] = field(default_factory=list)


# ----- fault localisation ---------------------------------------------------

def localise(summary: RunSummary, source_lines: int) -> list[tuple[int, float]]:
    """Ochiai score per executed line, best first.

    Ties are common (every line run by exactly the same failing scenarios scores the same),
    so they are broken by fewer executions in passing scenarios, then by line number.
    """
    total_failed = sum(1 for r in summary.results if not r.passed)
    if total_failed == 0:
        return []
    ef = [0] * (source_lines + 2)
    ep = [0] * (source_lines + 2)
    for r in summary.results:
        bucket = ef if not r.passed else ep
        for line in set(r.covered_lines):
            if 0 < line < len(bucket):
                bucket[line] += 1
    scored = []
    for line in range(1, source_lines + 1):
        if ef[line] == 0:
            continue
        score = ef[line] / math.sqrt(total_failed * (ef[line] + ep[line]))
        scored.append((ep[line], line, round(score, 4)))
    scored.sort(key=lambda item: (-item[2], item[0], item[1]))
    return [(line, score) for _ep, line, score in scored]


# ----- generic edit vocabulary ----------------------------------------------
# Edits are grouped in tiers. The search tries tier 1 on every ranked line before
# any tier 2 edit, so a small budget covers cheap local edits across the program.

_RELATIONAL = ["<=", ">=", "<", ">", "==", "!="]
_REL_RE = re.compile(r"(?<![<>=!])(==|!=|<=|>=|<|>)(?!=)")
_BOOL_RE = re.compile(r"\b(and|or)\b")
_ARITH_RE = re.compile(r"(?<=\s)(\+|-|\*)(?=\s)")
_INT_RE = re.compile(r"(?<![\w.'\"])\d+(?![\w.'\"])")
_CONST_RE = re.compile(r"\b(ROUND_[A-Z_]+)\b")
_BOOL_LIT_RE = re.compile(r"\b(True|False)\b")
_ROUND_MODES = ["ROUND_HALF_UP", "ROUND_HALF_EVEN", "ROUND_HALF_DOWN", "ROUND_UP", "ROUND_DOWN", "ROUND_FLOOR", "ROUND_CEILING"]
_NAME_RE = re.compile(r"(?<![\w.'\"])[A-Za-z_][A-Za-z0-9_]*(?![\w'\"])")
_NOT_NAMES = {"self", "None", "True", "False", "and", "or", "not", "in", "is", "if", "else", "elif", "return",
              "pass", "for", "while", "def", "class", "import", "from", "raise", "try", "except", "with", "as",
              "lambda", "isinstance", "len", "str", "int", "float", "dict", "list", "set", "tuple", "bool"}


def _tier1(text: str) -> Iterator[tuple[str, str]]:
    """Local edits: relational, boolean, negation, arithmetic, constants, rounding modes, literal flips, operand deletion."""
    for m in _REL_RE.finditer(text):
        for alt in _RELATIONAL:
            if alt != m.group(1):
                yield "relational", text[:m.start()] + alt + text[m.end():]
    for m in _BOOL_RE.finditer(text):
        yield "boolean", text[:m.start()] + ("or" if m.group(1) == "and" else "and") + text[m.end():]
    for m in re.finditer(r"\s(and|or)\s+[^:#]+?(?=:|\s#|$)", text):
        yield "operand-deletion", text[:m.start()] + text[m.end():]
    if re.search(r"\bnot\s", text):
        yield "negation", re.sub(r"\bnot\s+", "", text, count=1)
    for m in _BOOL_LIT_RE.finditer(text):
        yield "literal-flip", text[:m.start()] + ("False" if m.group(1) == "True" else "True") + text[m.end():]
    for m in _ARITH_RE.finditer(text):
        for alt in ("+", "-", "*"):
            if alt != m.group(1):
                yield "arithmetic", text[:m.start()] + alt + text[m.end():]
    for m in _INT_RE.finditer(text):
        value = int(m.group(0))
        for alt in sorted({value + 1, max(value - 1, 0), 0, 1}):
            if alt != value:
                yield "constant", text[:m.start()] + str(alt) + text[m.end():]
    for m in _CONST_RE.finditer(text):
        for alt in _ROUND_MODES:
            if alt != m.group(1):
                yield "rounding-mode", text[:m.start()] + alt + text[m.end():]


def _donor_names(source_lines: list[str], line: int, window: int = 25) -> list[str]:
    """Identifiers used near `line`: candidates for variable substitution (scope-local, not global search)."""
    lo, hi = max(0, line - 1 - window), min(len(source_lines), line + window)
    names: list[str] = []
    for text in source_lines[lo:hi]:
        for m in _NAME_RE.finditer(text.split("#", 1)[0]):
            name = m.group(0)
            if name not in _NOT_NAMES and not name[0].isupper() and name not in names:
                names.append(name)
    return names


def _donor_statements(source_lines: list[str], line: int, window: int = 25) -> list[str]:
    """Simple statements near `line`, used to replace a placeholder or a deleted statement."""
    lo, hi = max(0, line - 1 - window), min(len(source_lines), line + window)
    indent = re.match(r"\s*", source_lines[line - 1]).group(0)
    donors, seen = [], set()
    for idx in range(lo, hi):
        if idx == line - 1:
            continue
        s = source_lines[idx].strip()
        if not s or s.startswith(("#", "def ", "class ", "return", "pass")) or s.endswith(":"):
            continue
        if s.startswith(("@", "else", "elif", "except", "finally")):
            continue
        candidate = indent + s
        if candidate not in seen:
            seen.add(candidate)
            donors.append(candidate)
    return donors


def _donor_rhs(source_lines: list[str], line: int, window: int = 25) -> list[str]:
    """Right-hand sides of nearby assignments: candidates for replacing an assignment's value."""
    lo, hi = max(0, line - 1 - window), min(len(source_lines), line + window)
    rhs, seen = [], set()
    for idx in range(lo, hi):
        m = re.match(r"\s*[A-Za-z_][\w.\[\]]*\s*=\s*(?!=)(.+?)\s*(#.*)?$", source_lines[idx])
        if m and m.group(1) not in seen:
            seen.add(m.group(1))
            rhs.append(m.group(1))
    return rhs


def candidate_edits(source: str, line: int) -> Iterator[tuple[int, str, str]]:
    """Yield (tier, edit_name, new_line_body) for one line, cheapest tier first. Duplicates are not filtered here."""
    lines = source.splitlines(keepends=True)
    body = lines[line - 1].rstrip("\n")
    if body.strip().startswith("#") or not body.strip():
        return
    for edit, new_body in _tier1(body):
        yield 1, edit, new_body
    code_part = body.split("#", 1)[0]
    names = _donor_names(lines, line)
    for m in _INT_RE.finditer(code_part):
        for name in names:
            yield 2, "variable-substitution", body[:m.start()] + name + body[m.end():]
    for m in _NAME_RE.finditer(code_part):
        if m.group(0) in _NOT_NAMES:
            continue
        for name in names:
            if name != m.group(0):
                yield 2, "variable-substitution", body[:m.start()] + name + body[m.end():]
    stripped = body.strip()
    assign = re.match(r"^(\s*[A-Za-z_][\w.\[\]]*\s*=\s*)(?!=)(.+?)(\s*#.*)?$", body)
    if assign:
        for rhs in _donor_rhs(lines, line):
            if rhs != assign.group(2):
                yield 3, "donor-expression", assign.group(1) + rhs + (assign.group(3) or "")
    if stripped == "pass" or stripped.startswith("pass "):
        for donor in _donor_statements(lines, line):
            yield 3, "donor-statement", donor
    elif stripped and not assign:
        yield 3, "delete-statement", re.match(r"\s*", body).group(0) + "pass"


def iter_candidates(source: str, ranking: list[tuple[int, float]]) -> Iterator[Candidate]:
    """Tier-major order over ranked lines, with syntax and compile checks and no duplicates."""
    lines = source.splitlines(keepends=True)
    seen: set[str] = set()
    for tier in (1, 2, 3):
        for line, _score in ranking:
            original = lines[line - 1]
            for t, edit, new_body in candidate_edits(source, line):
                if t != tier:
                    continue
                new_line = new_body + ("\n" if original.endswith("\n") else "")
                if new_line == original:
                    continue
                new_source = "".join(lines[:line - 1]) + new_line + "".join(lines[line:])
                if new_source in seen:
                    continue
                seen.add(new_source)
                try:
                    compile(new_source, "<candidate>", "exec")
                except SyntaxError:
                    continue
                yield Candidate(line=line, edit=edit, source=new_source, before=original.rstrip("\n"),
                                after=new_body)


# ----- repair workflow --------------------------------------------------------

def _suite(lab: Lab, source: str, *, run_seed: int, mutant: str | None, kind: str,
           collect_coverage: bool, persist: bool = True, scenarios: list[Scenario] | None = None,
           stop_on_failure: bool = False) -> RunSummary:
    module = load_module_from_source(source, filename=lab.adapter.source_path)
    return lab.runner.run_suite(scenarios or lab.adapter.scenarios, module, source=source, run_seed=run_seed,
                                mutant=mutant, kind=kind, collect_coverage=collect_coverage, persist=persist,
                                stop_on_failure=stop_on_failure)


def repair_source(lab: Lab, broken_source: str, *, label: str, workspace: Path, patch_dir: Path,
                  run_seed: int = 0, budget: int = DEFAULT_BUDGET,
                  certify_lab: Lab | None = None) -> RepairOutcome:
    """Repair `broken_source` using only the scenario suite as an oracle.

    The search runs in-process for speed. If `certify_lab` is given (an isolated lab),
    the accepted candidate is re-verified there, so the final verdict comes from
    subprocess-isolated scenario runs.
    """
    outcome = RepairOutcome(label=label)
    source_lines = broken_source.count("\n") + 1

    # 1. Reproduce with coverage.
    broken = _suite(lab, broken_source, run_seed=run_seed, mutant=label, kind="repair",
                    collect_coverage=True)
    failures = broken.failures()
    if not failures:
        outcome.notes.append("not reproduced: no scenario fails on this source")
        return outcome
    outcome.reproduced = True
    outcome.failing_scenarios = sorted({r.scenario_id for r in failures})
    outcome.bug_fingerprints = sorted({
        fingerprint(mutant=label, scenario_id=r.scenario_id, status=r.status,
                    error_type=r.error_type, message=r.error_message)
        for r in failures
    })

    # 2. Localise.
    ranking = localise(broken, source_lines)
    outcome.suspicious_lines = ranking

    # 3 + 4. Search and verify.
    checkpoint = workspace / label
    checkpoint.mkdir(parents=True, exist_ok=True)
    (checkpoint / "shop.broken.py").write_text(broken_source, encoding="utf-8")
    # Scenarios that failed on the broken source go first, so most rejected candidates
    # are rejected after one or two scenario runs.
    failing_ids = set(outcome.failing_scenarios)
    ordered = sorted(lab.adapter.scenarios, key=lambda sc: (sc.id not in failing_ids, sc.id))
    accepted: Candidate | None = None
    for cand in iter_candidates(broken_source, outcome.suspicious_lines):
        if outcome.candidates_tried >= budget:
            break
        outcome.candidates_tried += 1
        try:
            quick = _suite(lab, cand.source, run_seed=run_seed, mutant=None, kind="repair",
                           collect_coverage=False, persist=False, scenarios=ordered, stop_on_failure=True)
            if not quick.passed:
                continue
            held_out = _suite(lab, cand.source, run_seed=run_seed + HELD_OUT_SEED_OFFSET, mutant=None,
                              kind="repair", collect_coverage=False, persist=False)
        except Exception:  # a candidate that cannot even load is simply rejected
            continue
        if held_out.passed:
            accepted = cand
            break

    if accepted is not None and certify_lab is not None:
        certified = (_suite(certify_lab, accepted.source, run_seed=run_seed, mutant=None, kind="repair",
                            collect_coverage=False, persist=False).passed
                     and _suite(certify_lab, accepted.source, run_seed=run_seed + HELD_OUT_SEED_OFFSET,
                                mutant=None, kind="repair", collect_coverage=False, persist=False).passed)
        outcome.notes.append("isolated re-certification: " + ("passed" if certified else "FAILED"))
        if not certified:
            accepted = None
    if accepted is None:
        outcome.notes.append("no candidate passed the full suite on both seeds; defect left open")
        return outcome

    # 5. Checkpoint and patch.
    outcome.repaired = True
    outcome.accepted = accepted
    (checkpoint / "shop.repaired.py").write_text(accepted.source, encoding="utf-8")
    patch = "".join(difflib.unified_diff(
        broken_source.splitlines(keepends=True), accepted.source.splitlines(keepends=True),
        f"a/{lab.adapter.source_path}", f"b/{lab.adapter.source_path}"))
    patch_dir.mkdir(parents=True, exist_ok=True)
    patch_file = patch_dir / f"{label}.patch"
    patch_file.write_text(patch, encoding="utf-8")
    outcome.patch_path = str(patch_file)
    outcome.checkpoint_dir = str(checkpoint)
    outcome.notes.append(f"accepted edit ({accepted.edit}) at line {accepted.line}: "
                         f"{accepted.before.strip()!r} -> {accepted.after.strip()!r}")
    return outcome


def record_repair(lab: Lab, outcome: RepairOutcome) -> None:
    """Update bug status. Only verified repairs change the status, and the root cause text comes from the edit."""
    store = lab.runner.store
    if store is None or not outcome.repaired or outcome.accepted is None:
        return
    cause = f"line {outcome.accepted.line}: {outcome.accepted.before.strip()} -> {outcome.accepted.after.strip()}"
    for fp in outcome.bug_fingerprints:
        store.set_bug_status(fp, "verified_fixed", root_cause=cause, fix_note=outcome.patch_path)


def repair_mutant(lab: Lab, op: MutationOperator, *, workspace: Path, patch_dir: Path,
                  run_seed: int = 0, certify_lab: Lab | None = None) -> RepairOutcome:
    """Demonstration driver: inject a known defect, then repair it WITHOUT passing `op` to the repair.

    The injected operator is used only to create the broken source. Evaluation against
    the original source is reported separately by evaluate_against_truth().
    """
    broken = apply_mutation(lab.source, op)
    outcome = repair_source(lab, broken, label=op.name, workspace=workspace, patch_dir=patch_dir,
                            run_seed=run_seed, certify_lab=certify_lab)
    record_repair(lab, outcome)
    return outcome


def evaluate_against_truth(lab: Lab, outcome: RepairOutcome, original_source: str) -> str:
    """Classify an accepted repair: 'restored' (identical to the original) or 'alternative' (different, still passes)."""
    if not outcome.repaired or outcome.accepted is None:
        return "none"
    return "restored" if outcome.accepted.source == original_source else "alternative"
