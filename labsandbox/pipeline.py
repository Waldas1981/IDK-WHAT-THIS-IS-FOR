"""Execution pipeline (section 22.3): environment -> copy -> install -> build -> launch -> test.

Rules enforced here, not in prompts:
- A category is "done" only when a command that proves it exited 0 (and printed any expected text).
- A build command tagged "artifact" is "failed" unless it actually created a file.
- After the first failed command, later commands are "skipped", not "passed".
- Missing or too-old tools make the pipeline "blocked": nothing is claimed beyond that.
- "acceptance" is never set automatically; it needs user-defined criteria.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from labsandbox.platforms.base import (
    CATEGORY_KEYS, USER_DEFINED_CATEGORIES, PlatformAdapter, ProjectProfile, ToolRequirement,
)
from labsandbox.sandbox_exec import copy_project, run_in_dir

TOOL_PROBE_TIMEOUT_S = 30
TAIL_CHARS = 2000


@dataclass
class ToolCheck:
    name: str
    present: bool
    version: str | None
    ok: bool
    detail: str


@dataclass
class CommandRun:
    stage: str
    categories: tuple[str, ...]
    argv: tuple[str, ...]
    status: str  # ok, failed, timeout, error, skipped
    exit_code: int | None
    duration_s: float
    artifacts: tuple[str, ...] = ()
    stdout_tail: str = ""
    stderr_tail: str = ""
    note: str = ""


@dataclass
class PipelineReport:
    platform: str
    project: str
    work_dir: str
    profile: dict[str, Any] | None = None
    tools: list[ToolCheck] = field(default_factory=list)
    runs: list[CommandRun] = field(default_factory=list)
    categories: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def applicable_verified(self) -> bool:
        """Every category except user-defined acceptance is done or not applicable."""
        return all(status in ("done", "not_applicable") for key, status in self.categories.items()
                   if key not in USER_DEFINED_CATEGORIES)

    @property
    def fully_verified(self) -> bool:
        return all(status in ("done", "not_applicable") for status in self.categories.values())

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)


def _version_tuple(text: str) -> tuple[int, ...] | None:
    match = re.search(r"(\d+(?:\.\d+)*)", text)
    return tuple(int(part) for part in match.group(1).split(".")) if match else None


def check_tool(req: ToolRequirement) -> ToolCheck:
    if shutil.which(req.probe[0]) is None:
        return ToolCheck(req.name, False, None, False, f"not found on PATH. {req.install_hint}".strip())
    try:
        proc = subprocess.run(list(req.probe), capture_output=True, text=True,
                              timeout=TOOL_PROBE_TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return ToolCheck(req.name, True, None, False, f"probe failed: {exc}")
    text = (proc.stdout + proc.stderr).strip()
    first = text.splitlines()[0][:120] if text else ""
    if proc.returncode != 0:
        return ToolCheck(req.name, True, None, False, f"probe exited {proc.returncode}: {first}")
    if req.min_version is None:
        return ToolCheck(req.name, True, first, True, "")
    found = _version_tuple(first)
    needed = _version_tuple(req.min_version)
    ok = found is not None and found >= needed
    detail = "" if ok else f"version {first!r} is older than required {req.min_version} (or unreadable)"
    return ToolCheck(req.name, True, first, ok, detail)


def _tail(text: str) -> str:
    return text[-TAIL_CHARS:]


def run_pipeline(adapter: PlatformAdapter, project: Path, work_dir: Path) -> PipelineReport:
    """Run every applicable stage of `adapter` on a fresh copy of `project` in `work_dir`."""
    project = Path(project).resolve()
    profile: ProjectProfile = adapter.profile(project)
    report = PipelineReport(platform=adapter.name, project=str(project), work_dir=str(work_dir),
                            profile=asdict(profile))
    report.categories = {key: "not_started" for key in CATEGORY_KEYS}
    report.categories["acceptance"] = "not_started"
    for key in adapter.not_applicable():
        report.categories[key] = "not_applicable"
    if any(p.is_file() for p in project.rglob("*")):
        report.categories["source_written"] = "done"

    # Stage 1: environment.
    report.tools = [check_tool(req) for req in adapter.tools()]
    missing = [t for t in report.tools if not t.ok]
    specs = adapter.commands()
    if missing:
        names = ", ".join(t.name for t in missing)
        report.notes.append(f"environment incomplete ({names}); no build, launch or test was attempted")
        for spec in specs:
            report.runs.append(CommandRun(spec.stage, spec.categories, spec.argv, "skipped", None, 0.0,
                                          note="blocked: required tool missing or too old"))
        for spec in specs:
            for key in spec.categories:
                if report.categories[key] != "not_applicable":
                    report.categories[key] = "blocked"
        return report

    # Stage 2: copy, then run commands in order, stopping at the first failure.
    work = copy_project(project, work_dir)
    broken = False
    for spec in specs:
        if broken:
            report.runs.append(CommandRun(spec.stage, spec.categories, spec.argv, "skipped", None, 0.0,
                                          note="an earlier command failed"))
            continue
        result = run_in_dir(work, list(spec.argv), timeout_s=spec.timeout_s, memory_mb=spec.memory_mb,
                            network=spec.network)
        status, note = result.status, ""
        if status == "ok" and spec.expect is not None and spec.expect not in result.stdout:
            status, note = "failed", f"expected {spec.expect!r} in stdout"
        if status == "ok" and "artifact" in spec.categories and not result.files_changed_in_copy:
            status, note = "failed", "command succeeded but produced no new file"
        if status == "error":
            note = result.stderr.strip()[:300]
        report.runs.append(CommandRun(
            stage=spec.stage, categories=spec.categories, argv=tuple(spec.argv), status=status,
            exit_code=result.exit_code, duration_s=round(result.duration_s, 3),
            artifacts=result.files_changed_in_copy if "artifact" in spec.categories else (),
            stdout_tail=_tail(result.stdout), stderr_tail=_tail(result.stderr), note=note,
        ))
        if status != "ok":
            broken = True

    # Stage 3: derive categories from the runs that actually happened.
    for key in CATEGORY_KEYS:
        if report.categories[key] == "not_applicable":
            continue
        related = [r for r in report.runs if key in r.categories]
        if not related:
            continue
        statuses = {r.status for r in related}
        if statuses <= {"ok"}:
            report.categories[key] = "done"
        elif statuses & {"failed", "timeout", "error"}:
            report.categories[key] = "failed"
        else:
            report.categories[key] = "skipped"
    report.categories["acceptance"] = "not_started"
    report.notes.append("acceptance criteria are user-defined; this pipeline never marks them done")
    if any(r.status == "error" and "network=off" in r.note for r in report.runs):
        report.notes.append("network isolation unavailable on this host; network-off commands were not run")
    return report
