"""General isolated command runner.

Runs an arbitrary argv in a throwaway copy of a project directory, so the command
cannot modify the original tree. Limits: wall-clock timeout (the process is killed),
address-space cap (POSIX), and bounded captured output.

Network: network="off" runs the command in a new user + network namespace
(`unshare -rn`), so it has no external connectivity. This needs unprivileged user
namespaces. If the probe fails, the command is NOT run (fail closed).

Not isolated: filesystem access outside the copy (reads of other files are possible).
That needs a container or a mount namespace, which this module does not provide.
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


NETWORK_MODES = ("on", "off")


def network_namespace_available() -> bool:
    """True if this host can create an unprivileged network namespace."""
    if shutil.which("unshare") is None:
        return False
    probe = subprocess.run(["unshare", "-rn", "true"], capture_output=True, check=False)
    return probe.returncode == 0


def copy_project(project: Path, dest: Path) -> Path:
    """Copy a project tree to `dest` (must not exist). Heavy or generated folders are skipped."""
    project = Path(project).resolve()
    if not project.is_dir():
        raise FileNotFoundError(f"project directory not found: {project}")
    if dest.exists():
        raise FileExistsError(f"refusing to overwrite existing {dest}")
    shutil.copytree(project, dest, symlinks=True, ignore=shutil.ignore_patterns(
        ".git", "node_modules", "__pycache__", ".labsandbox", "reports"))
    return dest


def _check_network(network: str) -> None:
    if network not in NETWORK_MODES:
        raise ValueError(f"network must be one of {NETWORK_MODES}")


def run_in_dir(work: Path, argv: list[str], *, timeout_s: float = 60.0,
               memory_mb: int = DEFAULT_MEMORY_MB, env: dict[str, str] | None = None,
               network: str = "on") -> CommandResult:
    """Run `argv` inside `work` in place. Changes persist; files changed are reported."""
    if not argv:
        raise ValueError("argv must not be empty")
    _check_network(network)
    work = Path(work).resolve()
    if not work.is_dir():
        raise FileNotFoundError(f"work directory not found: {work}")
    if network == "off":
        if not network_namespace_available():
            return CommandResult(tuple(argv), "error", None, "",
                                 "network=off requested but unprivileged network namespaces are unavailable; "
                                 "command not run", 0.0, ())
        # Fresh namespaces start with loopback DOWN, so bring it up. Local services still work;
        # external networking stays unreachable. exec replaces sh, so the timeout kills the command itself.
        argv = ["unshare", "-rn", "sh", "-c", 'ip link set lo up 2>/dev/null; exec "$@"', "sh", *argv]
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


def run_in_copy(project: Path, argv: list[str], *, timeout_s: float = 60.0,
                memory_mb: int = DEFAULT_MEMORY_MB, env: dict[str, str] | None = None,
                network: str = "on") -> CommandResult:
    """Copy `project` to a temporary directory and run `argv` there. The copy is discarded."""
    if not argv:
        raise ValueError("argv must not be empty")
    _check_network(network)
    with tempfile.TemporaryDirectory(prefix="labsandbox-") as tmp:
        work = copy_project(Path(project), Path(tmp) / "work")
        return run_in_dir(work, argv, timeout_s=timeout_s, memory_mb=memory_mb, env=env, network=network)
