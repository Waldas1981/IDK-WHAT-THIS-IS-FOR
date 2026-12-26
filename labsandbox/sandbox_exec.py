"""General isolated command runner.

Runs an arbitrary argv in a throwaway copy of a project directory, so the command
cannot modify the original tree. Limits: wall-clock timeout (the process is killed),
address-space cap (POSIX), and bounded captured output.

Not isolated: network access and filesystem access outside the copy. Those need an
OS-level sandbox (namespaces, containers) that this module does not provide.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

OUTPUT_LIMIT = 20_000
DEFAULT_MEMORY_MB = 2048


@dataclass(frozen=True)
class CommandResult:
    argv: tuple[str, ...]
    status: str  # "ok", "failed", "timeout", "error"
    exit_code: int | None
    stdout: str
    stderr: str
    duration_s: float
    files_changed_in_copy: tuple[str, ...]


def _clip(text: str) -> str:
    return text if len(text) <= OUTPUT_LIMIT else text[:OUTPUT_LIMIT] + "\n[truncated]"


def _limits(memory_mb: int):  # noqa: ANN202
    def apply() -> None:
        try:
            import resource
        except ImportError:  # pragma: no cover
            return
        limit = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    return apply


def _snapshot(root: Path) -> dict[str, float]:
    return {str(p.relative_to(root)): p.stat().st_mtime for p in root.rglob("*") if p.is_file()}


def run_in_copy(project: Path, argv: list[str], *, timeout_s: float = 60.0,
                memory_mb: int = DEFAULT_MEMORY_MB, env: dict[str, str] | None = None) -> CommandResult:
    """Copy `project` to a temporary directory and run `argv` there."""
    if not argv:
        raise ValueError("argv must not be empty")
    project = Path(project).resolve()
    if not project.is_dir():
        raise FileNotFoundError(f"project directory not found: {project}")
    with tempfile.TemporaryDirectory(prefix="labsandbox-") as tmp:
        work = Path(tmp) / "work"
        shutil.copytree(project, work, symlinks=True, ignore=shutil.ignore_patterns(
            ".git", "node_modules", "__pycache__", ".labsandbox", "reports"))
        before = _snapshot(work)
        started = time.perf_counter()
        try:
            proc = subprocess.run(argv, cwd=str(work), capture_output=True, text=True,
                                  timeout=timeout_s, env=env, preexec_fn=_limits(memory_mb), check=False)
        except subprocess.TimeoutExpired as exc:
            return CommandResult(tuple(argv), "timeout", None, _clip(exc.stdout or ""), _clip(exc.stderr or ""),
                                 time.perf_counter() - started, ())
        except OSError as exc:
            return CommandResult(tuple(argv), "error", None, "", str(exc), time.perf_counter() - started, ())
        after = _snapshot(work)
        changed = tuple(sorted(p for p in after if before.get(p) != after[p]) + sorted(set(before) - set(after)))
        status = "ok" if proc.returncode == 0 else "failed"
        return CommandResult(tuple(argv), status, proc.returncode, _clip(proc.stdout), _clip(proc.stderr),
                             time.perf_counter() - started, changed)
