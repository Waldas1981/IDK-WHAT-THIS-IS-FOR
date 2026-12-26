"""SQLite results database: runs, results, bugs, features and performance samples.

Traces are stored after redaction (see observer.redact), so secrets never reach
the database even when a scenario accidentally logs them.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from labsandbox.model import ScenarioResult
from labsandbox.triage import fingerprint

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    project TEXT NOT NULL,
    kind TEXT NOT NULL,
    mutant TEXT,
    seed INTEGER NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    total INTEGER,
    passed_count INTEGER,
    failed_count INTEGER,
    passed INTEGER
);
CREATE TABLE IF NOT EXISTS results (
    result_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    scenario_id TEXT NOT NULL,
    iteration INTEGER NOT NULL,
    seed INTEGER NOT NULL,
    mutant TEXT,
    status TEXT NOT NULL,
    duration_ms REAL NOT NULL,
    checks INTEGER NOT NULL,
    kind TEXT NOT NULL,
    features TEXT NOT NULL,
    tags TEXT NOT NULL,
    error_type TEXT,
    error_message TEXT,
    trace TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_results_scenario ON results(scenario_id, status);
CREATE INDEX IF NOT EXISTS idx_results_run ON results(run_id);
CREATE TABLE IF NOT EXISTS bugs (
    fingerprint TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL,
    mutant TEXT,
    severity TEXT NOT NULL,
    title TEXT NOT NULL,
    status TEXT NOT NULL,
    root_cause TEXT,
    fix_note TEXT,
    first_result_id INTEGER,
    last_result_id INTEGER,
    occurrences INTEGER NOT NULL,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS features (
    name TEXT PRIMARY KEY,
    description TEXT,
    dependencies TEXT NOT NULL,
    expected TEXT,
    scenarios TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS perf_samples (
    sample_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    scenario_id TEXT NOT NULL,
    duration_ms REAL NOT NULL
);
"""


_ANY = object()  # sentinel: "do not filter by mutant"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(SCHEMA)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def integrity_check(self) -> bool:
        row = self._conn.execute("PRAGMA integrity_check").fetchone()
        return row[0] == "ok"

    # ----- runs ------------------------------------------------------------

    def start_run(self, run_id: str, *, project: str, seed: int, mutant: str | None, kind: str) -> None:
        self._conn.execute(
            "INSERT INTO runs (run_id, project, kind, mutant, seed, started_at) VALUES (?, ?, ?, ?, ?, ?)",
            (run_id, project, kind, mutant, seed, _now()))
        self._conn.commit()

    def finish_run(self, run_id: str, counts: dict[str, int], passed: bool) -> None:
        failed = counts["total"] - counts["pass"]
        self._conn.execute(
            "UPDATE runs SET finished_at=?, total=?, passed_count=?, failed_count=?, passed=? WHERE run_id=?",
            (_now(), counts["total"], counts["pass"], failed, int(passed), run_id))
        self._conn.commit()

    def runs(self, kind: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        if kind is None:
            rows = self._conn.execute("SELECT * FROM runs ORDER BY started_at DESC, rowid DESC LIMIT ?", (limit,))
        else:
            rows = self._conn.execute("SELECT * FROM runs WHERE kind=? ORDER BY started_at DESC, rowid DESC LIMIT ?",
                                      (kind, limit))
        return [dict(r) for r in rows]

    def latest_run_id(self, kind: str) -> str | None:
        row = self._conn.execute(
            "SELECT run_id FROM runs WHERE kind=? AND finished_at IS NOT NULL ORDER BY started_at DESC, rowid DESC LIMIT 1",
            (kind,)).fetchone()
        return row["run_id"] if row else None

    # ----- results ---------------------------------------------------------

    def record_result(self, result: ScenarioResult) -> int:
        cur = self._conn.execute(
            """INSERT INTO results (run_id, scenario_id, iteration, seed, mutant, status, duration_ms, checks,
                   kind, features, tags, error_type, error_message, trace)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (result.run_id, result.scenario_id, result.iteration, result.seed, result.mutant, result.status,
             result.duration_ms, result.checks, result.kind, json.dumps(list(result.features)),
             json.dumps(list(result.tags)), result.error_type, result.error_message, json.dumps(result.trace)))
        self._conn.execute("INSERT INTO perf_samples (run_id, scenario_id, duration_ms) VALUES (?,?,?)",
                           (result.run_id, result.scenario_id, result.duration_ms))
        self._conn.commit()
        return int(cur.lastrowid)

    def results(self, *, run_id: str | None = None, scenario_id: str | None = None,
                mutant: object = _ANY, limit: int = 500) -> list[dict[str, Any]]:
        clauses, params = [], []
        if run_id is not None:
            clauses.append("run_id=?")
            params.append(run_id)
        if scenario_id is not None:
            clauses.append("scenario_id=?")
            params.append(scenario_id)
        if mutant is not _ANY:
            clauses.append("mutant IS ?")
            params.append(mutant)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self._conn.execute(
            f"SELECT * FROM results {where} ORDER BY result_id DESC LIMIT ?", (*params, limit))
        return [self._decode(r) for r in rows]

    def get_result(self, result_id: int) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM results WHERE result_id=?", (result_id,)).fetchone()
        return self._decode(row) if row else None

    def last_passing_result(self, scenario_id: str, *, mutant: str | None = None) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM results WHERE scenario_id=? AND status='pass' AND mutant IS ? "
            "ORDER BY result_id DESC LIMIT 1", (scenario_id, mutant)).fetchone()
        return self._decode(row) if row else None

    def run_results(self, run_id: str) -> list[dict[str, Any]]:
        rows = self._conn.execute("SELECT * FROM results WHERE run_id=? ORDER BY result_id", (run_id,))
        return [self._decode(r) for r in rows]

    def scenario_history(self, scenario_id: str, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT result_id, run_id, status, duration_ms, checks, mutant, error_type, error_message "
            "FROM results WHERE scenario_id=? ORDER BY result_id DESC LIMIT ?", (scenario_id, limit))
        return [dict(r) for r in rows]

    def perf_history(self, scenario_id: str, limit: int = 200) -> list[float]:
        rows = self._conn.execute(
            "SELECT duration_ms FROM perf_samples WHERE scenario_id=? ORDER BY sample_id DESC LIMIT ?",
            (scenario_id, limit))
        return [float(r["duration_ms"]) for r in rows]

    @staticmethod
    def _decode(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for key in ("features", "tags", "trace"):
            if key in data and isinstance(data[key], str):
                data[key] = json.loads(data[key])
        return data

    # ----- bugs ------------------------------------------------------------

    def record_failure(self, result: ScenarioResult, severity: str | None) -> str:
        """Create or update the bug entry for a failing result and return its fingerprint."""
        fp = fingerprint(mutant=result.mutant, scenario_id=result.scenario_id, status=result.status,
                         error_type=result.error_type, message=result.error_message)
        now = _now()
        title = f"{result.scenario_id}: {result.status}" + (f" under mutant {result.mutant}" if result.mutant else "")
        existing = self._conn.execute("SELECT fingerprint FROM bugs WHERE fingerprint=?", (fp,)).fetchone()
        if existing is None:
            self._conn.execute(
                """INSERT INTO bugs (fingerprint, scenario_id, mutant, severity, title, status, root_cause, fix_note,
                       first_result_id, last_result_id, occurrences, first_seen, last_seen)
                   VALUES (?,?,?,?,?,'open',NULL,NULL,?,?,1,?,?)""",
                (fp, result.scenario_id, result.mutant, severity or "medium", title, result.result_id,
                 result.result_id, now, now))
        else:
            # A failure after a verified fix is a regression: reopen the bug.
            self._conn.execute(
                """UPDATE bugs SET occurrences=occurrences+1, last_result_id=?, last_seen=?, status='open'
                   WHERE fingerprint=?""", (result.result_id, now, fp))
        self._conn.commit()
        return fp

    def bugs(self, status: str | None = None) -> list[dict[str, Any]]:
        if status is None:
            rows = self._conn.execute("SELECT * FROM bugs ORDER BY severity, last_seen DESC")
        else:
            rows = self._conn.execute("SELECT * FROM bugs WHERE status=? ORDER BY severity, last_seen DESC", (status,))
        return [dict(r) for r in rows]

    def get_bug(self, fp: str) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM bugs WHERE fingerprint=?", (fp,)).fetchone()
        return dict(row) if row else None

    def set_bug_status(self, fp: str, status: str, *, root_cause: str | None = None,
                       fix_note: str | None = None) -> None:
        self._conn.execute(
            "UPDATE bugs SET status=?, root_cause=COALESCE(?, root_cause), fix_note=COALESCE(?, fix_note) "
            "WHERE fingerprint=?", (status, root_cause, fix_note, fp))
        self._conn.commit()

    # ----- features --------------------------------------------------------

    def save_features(self, features: list[dict[str, Any]]) -> None:
        now = _now()
        for f in features:
            self._conn.execute(
                """INSERT INTO features (name, description, dependencies, expected, scenarios, updated_at)
                   VALUES (?,?,?,?,?,?)
                   ON CONFLICT(name) DO UPDATE SET description=excluded.description,
                       dependencies=excluded.dependencies, expected=excluded.expected,
                       scenarios=excluded.scenarios, updated_at=excluded.updated_at""",
                (f["name"], f.get("description", ""), json.dumps(f.get("dependencies", [])),
                 f.get("expected", ""), json.dumps(f.get("scenarios", [])), now))
        self._conn.commit()

    def features(self) -> list[dict[str, Any]]:
        rows = self._conn.execute("SELECT * FROM features ORDER BY name")
        decoded = []
        for row in rows:
            data = dict(row)
            data["dependencies"] = json.loads(data["dependencies"])
            data["scenarios"] = json.loads(data["scenarios"])
            decoded.append(data)
        return decoded
