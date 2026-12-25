"""Process isolation: run each scenario in its own child process.

The parent sends the module source text and scenario identity to a worker
process over stdin. The worker rebuilds everything from that input, so it
never shares interpreter state with the laboratory or with other scenarios.

Guarantees:
- a hung scenario is killed when its time budget (plus a grace period) expires;
- a worker that crashes, exits non-zero or prints nothing parseable is recorded
  as an error, never as a pass;
- the worker's address space is capped (RLIMIT_AS) so runaway memory is stopped.

Not guaranteed: network or filesystem isolation. The worker runs as the same
user with access to the repository.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from labsandbox.model import Scenario, ScenarioResult

RESULT_PREFIX = "LABRESULT:"
DEFAULT_MEMORY_MB = 2048
GRACE_S = 10.0
REPO_ROOT = Path(__file__).resolve().parents[1]


def _limits(memory_mb: int):  # noqa: ANN202 - preexec_fn callable
    def apply() -> None:
        try:
            import resource
        except ImportError:  # pragma: no cover - non-POSIX
            return
        limit = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    return apply


class SubprocessExecutor:
    """Executes scenarios in isolated child processes. Satisfies runner.Executor."""

    def __init__(self, adapter_module: str, *, memory_mb: int = DEFAULT_MEMORY_MB,
                 python: str | None = None) -> None:
        if not adapter_module:
            raise ValueError("adapter_module is required so the worker can rebuild the project")
        self.adapter_module = adapter_module
        self.memory_mb = memory_mb
        self.python = python or sys.executable

    def execute(self, scenario: Scenario, *, source: str, seed: int, iteration: int, mutant: str | None,
                run_id: str, collect_coverage: bool) -> ScenarioResult:
        request = {
            "adapter": self.adapter_module,
            "scenario": scenario.id,
            "source": source,
            "seed": seed,
            "iteration": iteration,
            "mutant": mutant,
            "run_id": run_id,
            "collect_coverage": collect_coverage,
        }
        env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}
        try:
            proc = subprocess.run(
                [self.python, "-m", "labsandbox.worker"],
                input=json.dumps(request), capture_output=True, text=True,
                timeout=scenario.timeout_s + GRACE_S, cwd=str(REPO_ROOT), env=env,
                preexec_fn=_limits(self.memory_mb), check=False,
            )
        except subprocess.TimeoutExpired:
            return _synthetic(scenario, seed, iteration, mutant, run_id, "timeout", "TimeoutError",
                              f"worker process killed after {scenario.timeout_s + GRACE_S:.0f}s")
        line = next((ln for ln in proc.stdout.splitlines() if ln.startswith(RESULT_PREFIX)), None)
        if proc.returncode != 0 or line is None:
            tail = (proc.stderr or "").strip().splitlines()[-3:]
            return _synthetic(scenario, seed, iteration, mutant, run_id, "error", "WorkerFailure",
                              f"exit {proc.returncode}: {' | '.join(tail)[:500]}")
        data: dict[str, Any] = json.loads(line[len(RESULT_PREFIX):])
        return ScenarioResult.from_dict(data)


def _synthetic(scenario: Scenario, seed: int, iteration: int, mutant: str | None, run_id: str,
               status: str, error_type: str, message: str) -> ScenarioResult:
    return ScenarioResult(run_id=run_id, scenario_id=scenario.id, iteration=iteration, seed=seed,
                          status=status, duration_ms=scenario.timeout_s * 1000.0, checks=0,
                          features=scenario.features, kind=scenario.kind, tags=scenario.tags,
                          mutant=mutant, error_type=error_type, error_message=message)
