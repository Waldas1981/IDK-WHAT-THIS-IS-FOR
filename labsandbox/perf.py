"""Performance monitoring: baselines, regression detection and system metrics."""

from __future__ import annotations

import json
import os
import platform
import shutil
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

DEFAULT_TOLERANCE = 1.5   # current median may be up to 1.5x the baseline
DEFAULT_MIN_DELTA_MS = 5.0  # ...and must also be at least 5 ms slower, to ignore timer noise


def medians_from_results(results: Iterable[dict[str, Any]]) -> dict[str, float]:
    """Median duration per scenario, using only passing executions (failures are not performance evidence)."""
    grouped: dict[str, list[float]] = {}
    for r in results:
        if r["status"] == "pass":
            grouped.setdefault(r["scenario_id"], []).append(float(r["duration_ms"]))
    return {sid: round(statistics.median(values), 3) for sid, values in sorted(grouped.items())}


def load_baseline(path: str | Path) -> dict[str, Any] | None:
    p = Path(path)
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def save_baseline(path: str | Path, medians: dict[str, float], *, note: str = "") -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": note,
        "medians_ms": medians,
    }
    p.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def compare(current: dict[str, float], baseline: dict[str, float], *, tolerance: float = DEFAULT_TOLERANCE,
            min_delta_ms: float = DEFAULT_MIN_DELTA_MS) -> list[dict[str, Any]]:
    """Return scenarios that are slower than the baseline beyond both thresholds."""
    regressions = []
    for scenario_id, now in sorted(current.items()):
        before = baseline.get(scenario_id)
        if before is None or before <= 0:
            continue
        if now > before * tolerance and now - before > min_delta_ms:
            regressions.append({"scenario_id": scenario_id, "baseline_ms": before, "current_ms": now,
                                "ratio": round(now / before, 2)})
    return regressions


def system_snapshot(path: str | Path = ".") -> dict[str, Any]:
    """Real host metrics read from the operating system (Linux /proc where available)."""
    snapshot: dict[str, Any] = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
    }
    try:
        snapshot["load_average"] = [round(x, 2) for x in os.getloadavg()]
    except OSError:
        snapshot["load_average"] = None
    meminfo: dict[str, int] = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            key, _, rest = line.partition(":")
            meminfo[key] = int(rest.strip().split()[0]) * 1024
        snapshot["memory_total_mb"] = round(meminfo["MemTotal"] / 2**20)
        snapshot["memory_available_mb"] = round(meminfo["MemAvailable"] / 2**20)
    except (OSError, KeyError, ValueError):
        snapshot["memory_total_mb"] = snapshot["memory_available_mb"] = None
    usage = shutil.disk_usage(path)
    snapshot["disk_free_gb"] = round(usage.free / 2**30, 2)
    return snapshot
