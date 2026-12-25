"""Reports: Markdown summaries and a static, read-only HTML dashboard.

Every number shown comes from the results database or from the host system.
Nothing is decorative or estimated. Where evidence is missing, the report says so.
"""

from __future__ import annotations

import html
from datetime import datetime, timezone
from typing import Any

from labsandbox.perf import compare, medians_from_results
from labsandbox.registry import FeatureRegistry
from labsandbox.store import Store


def feature_status(registry: FeatureRegistry, results: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Derive each feature's status from the executions of one run."""
    by_scenario = {r["scenario_id"]: r for r in results}
    statuses: dict[str, dict[str, Any]] = {}
    for feature in registry.all():
        linked = [by_scenario[s] for s in feature.scenarios if s in by_scenario]
        if not linked:
            status = "untested"
        elif all(r["status"] == "pass" for r in linked):
            status = "pass"
        else:
            status = "fail"
        statuses[feature.name] = {"status": status, "scenarios": len(feature.scenarios),
                                  "executed": len(linked)}
    return statuses


def _latest(store: Store, kind: str) -> str | None:
    return store.latest_run_id(kind)


def _md_table(headers: list[str], rows: list[list[Any]]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        out.append("| " + " | ".join(str(c).replace("|", "\\|").replace("\n", " ") for c in row) + " |")
    return "\n".join(out)


def markdown_report(store: Store, registry: FeatureRegistry, *, baseline_medians: dict[str, float] | None = None,
                    tolerance: float | None = None) -> str:
    lines = ["# Laboratory report", "", f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC}.", ""]
    run_id = _latest(store, "baseline")
    if run_id is None:
        lines += ["No baseline run has been recorded yet. Run `python -m labsandbox run`.", ""]
        return "\n".join(lines)

    run = next(r for r in store.runs("baseline", limit=500) if r["run_id"] == run_id)
    results = store.run_results(run_id)
    counts = {s: sum(1 for r in results if r["status"] == s) for s in ("pass", "fail", "error", "timeout", "inconclusive")}
    lines += [
        "## Baseline run", "",
        f"- Run: `{run_id}` (seed {run['seed']})",
        f"- Executions: {len(results)}; pass {counts['pass']}, fail {counts['fail']}, error {counts['error']}, "
        f"timeout {counts['timeout']}, inconclusive {counts['inconclusive']}",
        f"- Verdict: **{'PASSED' if run['passed'] else 'NOT PASSED'}**", "",
    ]

    executed = {r["scenario_id"] for r in results}
    cov = registry.coverage(executed)
    lines += ["## Feature coverage", "",
              f"{len(cov['covered'])} of {cov['total']} registered features ({cov['percent']}%) are exercised "
              "by at least one executed scenario.", ""]
    if cov["uncovered"]:
        lines += [f"Untested features: {', '.join(cov['uncovered'])}", ""]

    failing = [r for r in results if r["status"] != "pass"]
    lines += ["## Failed executions", ""]
    if failing:
        lines.append(_md_table(["Result", "Scenario", "Status", "Error", "Message"], [
            [r["result_id"], r["scenario_id"], r["status"], r["error_type"] or "", (r["error_message"] or "")[:160]]
            for r in failing]))
    else:
        lines.append("None.")
    lines.append("")

    lines += ["## Bugs in the unmodified application", ""]
    real = [b for b in store.bugs() if b["mutant"] is None]
    if real:
        lines.append(_md_table(["Severity", "Status", "Scenario", "Occurrences", "Fingerprint", "Root cause"], [
            [b["severity"], b["status"], b["scenario_id"], b["occurrences"], b["fingerprint"],
             b["root_cause"] or ""] for b in real]))
    else:
        lines.append("No baseline bugs recorded.")
    lines.append("")

    seeded = [b for b in store.bugs() if b["mutant"] is not None]
    lines += ["## Mutation testing (seeded defects)", "",
              f"{len(seeded)} seeded-defect failure records exist; see `bugs` for per-scenario detail.", ""]
    latest = _latest_mutant_runs(store)
    if not latest:
        lines.append("Not run yet. Use `python -m labsandbox mutate`.")
    else:
        detected = sum(1 for r in latest.values() if not r["passed"])
        lines.append(f"Detected {detected} of {len(latest)} seeded defects in their latest run. "
                     "A defect counts as detected when at least one scenario fails under it.")
        lines.append("")
        lines.append(_md_table(["Seeded defect", "Failing executions", "Detected"], [
            [name, sum(1 for x in store.run_results(r["run_id"]) if x["status"] != "pass"),
             "yes" if not r["passed"] else "NO"] for name, r in sorted(latest.items())]))
    lines.append("")

    lines += ["## Performance", ""]
    medians = medians_from_results(results)
    if baseline_medians is None:
        lines.append("No performance baseline stored; regression detection is not active. "
                     "Create one with `python -m labsandbox perf --update-baseline`.")
    else:
        regressions = compare(medians, baseline_medians,
                              **({} if tolerance is None else {"tolerance": tolerance}))
        if regressions:
            lines.append(_md_table(["Scenario", "Baseline ms", "Current ms", "Ratio"], [
                [r["scenario_id"], r["baseline_ms"], r["current_ms"], r["ratio"]] for r in regressions]))
        else:
            lines.append(f"No regressions against the stored baseline across {len(medians)} scenarios.")
    lines.append("")
    return "\n".join(lines)


def dashboard_html(store: Store, registry: FeatureRegistry, *, system: dict[str, Any],
                   baseline_medians: dict[str, float] | None = None) -> str:
    """Static HTML dashboard. Read-only: testing is controlled from the command line."""
    e = html.escape
    run_id = _latest(store, "baseline")
    results = store.run_results(run_id) if run_id else []
    counts = {s: sum(1 for r in results if r["status"] == s) for s in ("pass", "fail", "error", "timeout", "inconclusive")}
    statuses = feature_status(registry, results)
    tested = sum(1 for s in statuses.values() if s["status"] != "untested")
    cov = registry.coverage({r["scenario_id"] for r in results})
    bugs = store.bugs()
    real_bugs = [b for b in bugs if b["mutant"] is None]
    seeded_bugs = [b for b in bugs if b["mutant"] is not None]
    open_real = [b for b in real_bugs if b["status"] == "open"]
    open_seeded = [b for b in seeded_bugs if b["status"] == "open"]
    latest_mutants = _latest_mutant_runs(store)
    mutation_killed = _mutation_summary(latest_mutants)

    def card(label: str, value: Any) -> str:
        return f'<div class="card"><div class="v">{e(str(value))}</div><div class="l">{e(label)}</div></div>'

    feature_rows = "".join(
        f"<tr><td>{e(name)}</td><td class='s-{e(s['status'])}'>{e(s['status'])}</td>"
        f"<td>{s['executed']}/{s['scenarios']}</td></tr>" for name, s in statuses.items())
    bug_rows = "".join(
        f"<tr><td class='sev-{e(b['severity'])}'>{e(b['severity'])}</td><td>{e(b['status'])}</td>"
        f"<td>{e(b['scenario_id'])}</td><td>{e(b['mutant'] or 'baseline')}</td>"
        f"<td>{b['occurrences']}</td><td>{e(b['root_cause'] or '')}</td></tr>" for b in bugs) or \
        "<tr><td colspan='6'>No bugs recorded.</td></tr>"
    perf_rows = ""
    if results:
        medians = medians_from_results(results)
        for sid, ms in medians.items():
            base = (baseline_medians or {}).get(sid)
            perf_rows += f"<tr><td>{e(sid)}</td><td>{ms}</td><td>{'' if base is None else base}</td></tr>"
    run_rows = "".join(
        f"<tr><td>{e(r['run_id'])}</td><td>{e(r['kind'])}</td><td>{e(r['mutant'] or '')}</td>"
        f"<td>{r['total'] if r['total'] is not None else ''}</td>"
        f"<td>{'yes' if r['passed'] else 'no'}</td></tr>" for r in store.runs(limit=15))
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Laboratory dashboard</title>
<style>
body{{font-family:system-ui,sans-serif;margin:24px;background:#f6f7f9;color:#1d2330}}
h1{{margin-bottom:4px}} h2{{margin-top:28px;border-bottom:1px solid #d0d5dd;padding-bottom:4px}}
.cards{{display:flex;flex-wrap:wrap;gap:12px}} .card{{background:#fff;border:1px solid #d0d5dd;border-radius:8px;padding:12px 16px;min-width:130px}}
.v{{font-size:24px;font-weight:600}} .l{{font-size:12px;color:#596377}}
table{{border-collapse:collapse;width:100%;background:#fff;font-size:14px}} th,td{{border:1px solid #e3e7ee;padding:6px 8px;text-align:left}}
th{{background:#eef1f6}} .s-pass{{color:#067647}} .s-fail,.s-error{{color:#b42318}} .s-untested{{color:#8a5a00}}
.sev-critical{{color:#b42318;font-weight:600}} .sev-high{{color:#c4320a}} .sev-medium{{color:#8a5a00}} .sev-low{{color:#596377}}
.note{{color:#596377;font-size:13px}}
</style></head><body>
<h1>Autonomous laboratory dashboard</h1>
<div class="note">Generated {e(generated)} from the results database. Read-only; control testing with the command line.</div>
<h2>Overview</h2>
<div class="cards">
{card('Features discovered', len(registry))}
{card('Features exercised', f"{tested}/{len(registry)}")}
{card('Feature coverage', f"{cov['percent']}%")}
{card('Executions passed', f"{counts['pass']}/{len(results)}" if results else 'no run')}
{card('Failed / errored / timed out', f"{counts['fail']} / {counts['error']} / {counts['timeout']}" if results else '-')}
{card('Open bugs (baseline)', len(open_real))}
{card('Seeded defects open', len(open_seeded))}
{card('Seeded defects detected', mutation_killed)}
</div>
<h2>Feature explorer</h2>
<table><tr><th>Feature</th><th>Status (latest baseline)</th><th>Scenarios executed</th></tr>{feature_rows}</table>
<h2>Bug management</h2>
<p class="note">{len(real_bugs)} baseline bug(s) and {len(seeded_bugs)} seeded-defect record(s).</p>
<table><tr><th>Severity</th><th>Status</th><th>Scenario</th><th>Mutant</th><th>Occurrences</th><th>Root cause / fix</th></tr>{bug_rows}</table>
<h2>Performance (median ms, passing executions)</h2>
<table><tr><th>Scenario</th><th>Current median</th><th>Stored baseline</th></tr>{perf_rows or "<tr><td colspan='3'>No passing executions.</td></tr>"}</table>
<h2>System monitoring (host, at generation time)</h2>
<div class="cards">
{card('CPU cores', system.get('cpu_count'))}
{card('Load average (1/5/15 min)', ' / '.join(str(x) for x in (system.get('load_average') or [])) or 'n/a')}
{card('Memory available (MB)', system.get('memory_available_mb') if system.get('memory_available_mb') is not None else 'n/a')}
{card('Disk free (GB)', system.get('disk_free_gb'))}
</div>
<h2>Recent runs</h2>
<table><tr><th>Run</th><th>Kind</th><th>Mutant</th><th>Executions</th><th>Passed</th></tr>{run_rows or "<tr><td colspan='5'>No runs.</td></tr>"}</table>
<p class="note">Seeded defects are deliberate mutants used to measure detection; they are not product bugs.
Baseline bugs are failures of the unmodified application.</p>
</body></html>
"""


def _latest_mutant_runs(store: Store) -> dict[str, dict[str, Any]]:
    """Most recent mutation run for each seeded defect."""
    latest: dict[str, dict[str, Any]] = {}
    for run in store.runs("mutation", limit=1000):  # newest first
        if run["mutant"] is not None and run["mutant"] not in latest:
            latest[run["mutant"]] = run
    return latest


def _mutation_summary(latest: dict[str, dict[str, Any]]) -> str:
    if not latest:
        return "not run"
    detected = sum(1 for r in latest.values() if not r["passed"])
    return f"{detected}/{len(latest)}"
