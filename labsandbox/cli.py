"""Command-line interface: python -m labsandbox <command>."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from labsandbox import __version__
from labsandbox.adapters import REPO_ROOT, AdapterError, load_adapter
from labsandbox.debugger import ReplayError, compare_with_passing, replay
from labsandbox.health import check_health
from labsandbox.mutation import run_mutation_testing
from labsandbox.perf import load_baseline, medians_from_results, save_baseline, compare, system_snapshot
from labsandbox.pipeline import run_pipeline
from labsandbox.platforms import ADAPTERS, PLANNED_PLATFORMS, by_name, detect
from labsandbox.repair import repair_mutant
from labsandbox.report import dashboard_html, markdown_report
from labsandbox.store import Store

DEFAULT_PROJECT = "lab_suites.shop_project"
DEFAULT_DB = REPO_ROOT / ".labsandbox" / "results.db"
REPORTS = REPO_ROOT / "reports"
PERF_BASELINE = REPO_ROOT / ".labsandbox" / "perf_baseline.json"


def _lab(args, store=None):
    adapter = load_adapter(args.project)
    return adapter.build(store)


def _store(args) -> Store:
    return Store(args.db)


def cmd_health(args) -> int:
    with _store(args) as store:
        lab = _lab(args, store)
        report = check_health(runner=lab.runner, registry=lab.registry, scenarios=lab.scenarios,
                              module=lab.module, store=store)
    print(f"Health: {'OK' if report.ok else 'FAILED'}")
    for p in report.problems:
        print(f"  PROBLEM: {p}")
    for w in report.warnings:
        print(f"  warning: {w}")
    for cid, status in report.canaries.items():
        print(f"  canary {cid}: {status}")
    return 0 if report.ok else 2


def cmd_features(args) -> int:
    lab = _lab(args)
    executed = {s.id for s in lab.scenarios}
    cov = lab.registry.coverage(executed)
    print(f"{'feature':<20}{'scenarios':<11}description")
    for f in lab.registry.all():
        print(f"{f.name:<20}{len(f.scenarios):<11}{f.description}")
    print(f"\nCoverage (features linked to scenarios): {cov['percent']}% ({len(cov['covered'])}/{cov['total']})")
    return 0


def cmd_scenarios(args) -> int:
    lab = _lab(args)
    for s in lab.scenarios:
        print(f"{s.id:<42}{s.kind:<12}{','.join(s.tags):<26}{s.description}")
    return 0


def _select(args):
    if not args.scenario:
        return None
    wanted = set(args.scenario)
    return lambda sc: sc.id in wanted or any(sc.id.startswith(w) for w in wanted)


def cmd_run(args) -> int:
    with _store(args) as store:
        lab = _lab(args, store)
        health = check_health(runner=lab.runner, registry=lab.registry, scenarios=lab.scenarios,
                              module=lab.module, store=store)
        if not health.ok:
            print("Health gate failed; results would not be trustworthy:")
            for p in health.problems:
                print(f"  PROBLEM: {p}")
            return 2
        select = _select(args)
        selected = [sc for sc in lab.scenarios if select is None or select(sc)]
        if not selected:
            print(f"no scenario matches {args.scenario}; nothing was run")
            return 2
        # Filtered runs are recorded as "partial" so they never replace the full baseline.
        kind = "baseline" if args.scenario is None else "partial"
        summary = lab.runner.run_suite(selected, lab.module, source=lab.source, run_seed=args.seed, kind=kind)
        store.save_features([{"name": f.name, "description": f.description, "dependencies": list(f.dependencies),
                              "expected": f.expected, "scenarios": f.scenarios} for f in lab.registry.all()])
    _print_run(summary)
    return 0 if summary.passed else 1


def _print_run(summary) -> None:
    print(f"Run {summary.run_id} ({summary.kind}): {summary.counts()}")
    for r in summary.results:
        if r.status != "pass" or r.duration_ms > 1000:
            tag = r.status.upper() if r.status != "pass" else "SLOW"
            print(f"  [{tag}] {r.scenario_id} ({r.duration_ms:.0f} ms): {r.error_type or ''} {r.error_message or ''}"
                  f" [result {r.result_id}]")
    print(f"Verdict: {'PASSED' if summary.passed else 'NOT PASSED'}")


def cmd_mutate(args) -> int:
    with _store(args) as store:
        lab = _lab(args, store)
        report = run_mutation_testing(lab, run_seed=args.seed)
    print(f"Baseline run {report.baseline_run_id}; pre-existing failures: {report.baseline_failures or 'none'}")
    for o in report.outcomes:
        if not o.applied:
            print(f"  INVALID  {o.operator.name}: {o.note}")
        elif o.killed:
            print(f"  killed   {o.operator.name}: by {', '.join(o.failing_scenarios)}")
        else:
            print(f"  SURVIVED {o.operator.name}: no scenario detected this defect")
    print(f"Mutation score: {report.score}% ({len(report.killed)}/{len(report.valid_mutants)} killed)")
    survivors = [o for o in report.valid_mutants if not o.killed]
    return 0 if not survivors and len(report.valid_mutants) == len(report.outcomes) else 1


def cmd_repair(args) -> int:
    with _store(args) as store:
        lab = _lab(args, store)
        ops = {op.name: op for op in lab.adapter.mutation_operators}
        if args.mutant:
            if args.mutant not in ops:
                print(f"unknown mutant {args.mutant!r}; choose from: {', '.join(ops)}")
                return 2
            targets = [ops[args.mutant]]
        else:
            targets = list(ops.values())
        workspace = REPO_ROOT / ".labsandbox" / "checkpoints"
        patches = REPORTS / "repairs"
        # Search and certification both run in isolated child processes.
        isolated = load_adapter(args.project).build(store, isolation="subprocess")
        exit_code = 0
        for op in targets:
            outcome = repair_mutant(isolated, op, workspace=workspace, patch_dir=patches, run_seed=args.seed,
                                    certify_lab=isolated)
            if not outcome.reproduced:
                print(f"{op.name}: not reproduced ({'; '.join(outcome.notes)})")
                exit_code = 1
                continue
            print(f"{op.name}: reproduced by {len(outcome.failing_scenarios)} scenario(s) -> "
                  f"{'REPAIRED' if outcome.repaired else 'OPEN'}")
            if outcome.accepted is not None:
                print(f"  edit: {outcome.accepted.edit}: {outcome.accepted.after.strip()}")
            if outcome.patch_path:
                print(f"  patch: {Path(outcome.patch_path).relative_to(REPO_ROOT)}")
            for note in outcome.notes:
                print(f"  note: {note}")
            if not outcome.repaired:
                exit_code = 1
    return exit_code


def cmd_replay(args) -> int:
    with _store(args) as store:
        lab = _lab(args, store)
        scenarios = {s.id: s for s in lab.scenarios}

        def module_for(mutant):
            if mutant is None:
                return lab.module
            from labsandbox.faults import apply_mutation, load_module_from_source
            op = next(o for o in lab.adapter.mutation_operators if o.name == mutant)
            return load_module_from_source(apply_mutation(lab.source, op), filename=f"<mutant {mutant}>")

        try:
            report = replay(store, lab.runner, scenarios, module_for, args.result_id)
        except ReplayError as exc:
            print(f"replay failed: {exc}")
            return 2
        print(f"original #{report.original_id}: {report.original_status}; replay: {report.replay_status}; "
              f"reproduced={report.reproduced}; identical trace={report.trace_identical}")
        for line in report.differences[:80]:
            print(line)
    return 0 if report.reproduced and report.trace_identical else 1


def cmd_compare(args) -> int:
    with _store(args) as store:
        diff = compare_with_passing(store, args.result_id)
    print("\n".join(diff[:200]) if diff else "traces are identical")
    return 0


def cmd_bugs(args) -> int:
    with _store(args) as store:
        bugs = store.bugs(args.status)
    if not bugs:
        print("no bugs recorded")
    for b in bugs:
        print(f"[{b['severity']:<8}] {b['status']:<15} x{b['occurrences']:<3} {b['title']}  ({b['fingerprint']})")
        if b["root_cause"]:
            print(f"           cause: {b['root_cause']}")
        if b["fix_note"]:
            print(f"           fix:   {b['fix_note']}")
    return 0


def cmd_perf(args) -> int:
    with _store(args) as store:
        run_id = store.latest_run_id("baseline")
        if run_id is None:
            print("no baseline run recorded; run `python -m labsandbox run` first")
            return 2
        medians = medians_from_results(store.run_results(run_id))
    if args.update_baseline:
        save_baseline(PERF_BASELINE, medians, note=f"from run {run_id}")
        print(f"performance baseline written to {PERF_BASELINE.relative_to(REPO_ROOT)} ({len(medians)} scenarios)")
        return 0
    stored = load_baseline(PERF_BASELINE)
    if stored is None:
        print("no performance baseline; use --update-baseline to create one")
        for sid, ms in medians.items():
            print(f"  {sid:<42}{ms:>10.2f} ms")
        return 0
    regressions = compare(medians, stored["medians_ms"])
    for r in regressions:
        print(f"  REGRESSION {r['scenario_id']}: {r['baseline_ms']} ms -> {r['current_ms']} ms (x{r['ratio']})")
    print("no regressions" if not regressions else f"{len(regressions)} regression(s)")
    return 1 if regressions else 0


def cmd_report(args) -> int:
    with _store(args) as store:
        lab = _lab(args, store)
        stored = load_baseline(PERF_BASELINE)
        text = markdown_report(store, lab.registry, baseline_medians=stored["medians_ms"] if stored else None)
    out = Path(args.out) if args.out else REPORTS / "latest.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"report written to {out}")
    return 0


def cmd_dashboard(args) -> int:
    with _store(args) as store:
        lab = _lab(args, store)
        stored = load_baseline(PERF_BASELINE)
        text = dashboard_html(store, lab.registry, system=system_snapshot(REPO_ROOT),
                              baseline_medians=stored["medians_ms"] if stored else None)
    out = Path(args.out) if args.out else REPORTS / "dashboard.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"dashboard written to {out}")
    return 0


def cmd_cycle(args) -> int:
    """Full autonomous cycle: health -> baseline -> mutation -> repair -> reports.

    The cycle stops at the health gate: results from a broken laboratory are not evidence.
    """
    args.scenario = None
    args.mutant = None
    args.out = None
    print("== 1. health gate")
    if cmd_health(args) != 0:
        print("cycle aborted: the laboratory failed its own health checks")
        return 2
    print("== 2. baseline run")
    failures = cmd_run(args)
    print("== 3. mutation testing")
    mutation_code = cmd_mutate(args)
    print("== 4. repair verification for every defect")
    repair_code = cmd_repair(args)
    print("== 5. reports")
    cmd_report(args)
    cmd_dashboard(args)
    return 1 if (failures or mutation_code or repair_code) else 0


def cmd_platforms(args) -> int:
    print("Supported platform adapters:")
    for adapter in ADAPTERS:
        print(f"  {adapter.name:22} markers: {', '.join(adapter.marker_files)}")
    print("Planned, NOT supported (no adapter; nothing is claimed for these):")
    print("  " + ", ".join(PLANNED_PLATFORMS))
    return 0


def cmd_pipeline(args) -> int:
    import time
    project = Path(args.project_dir).resolve()
    if not project.is_dir():
        print(f"not a directory: {project}")
        return 2
    try:
        adapter = by_name(args.platform) if args.platform else detect(project)
    except KeyError as exc:
        print(exc.args[0])
        return 2
    if adapter is None:
        print("unsupported project: no platform adapter matches its marker files.")
        print("Run `labsandbox platforms` for the list. Nothing was built or tested.")
        return 2
    work_root = REPO_ROOT / ".labsandbox" / "pipeline"
    work = work_root / f"{project.name}-{time.strftime('%Y%m%dT%H%M%S')}"
    work.parent.mkdir(parents=True, exist_ok=True)
    report = run_pipeline(adapter, project, work)
    print(f"platform: {report.platform}   project: {report.project}")
    for tool in report.tools:
        mark = "ok" if tool.ok else "MISSING/OLD"
        print(f"  tool {tool.name:8} {mark:12} {tool.version or ''} {tool.detail}".rstrip())
    for run in report.runs:
        print(f"  [{run.stage:7}] {run.status:8} {' '.join(run.argv)}" + (f"  ({run.note})" if run.note else ""))
    print("completion (section 22.8):")
    for key, status in report.categories.items():
        print(f"  {key:26} {status}")
    for note in report.notes:
        print(f"  note: {note}")
    report_path = work.with_suffix(".report.json")
    report_path.write_text(report.to_json(), encoding="utf-8")
    print(f"full report: {report_path.relative_to(REPO_ROOT)}")
    print("applicable categories verified: " + ("YES" if report.applicable_verified else "NO"))
    return 0 if report.applicable_verified else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="labsandbox", description="Autonomous testing laboratory.")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--project", default=DEFAULT_PROJECT, help="project adapter module")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="results database path")
    parser.add_argument("--seed", type=int, default=0, help="run seed (same seed = same inputs)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("health", help="verify the laboratory itself").set_defaults(func=cmd_health)
    sub.add_parser("features", help="list discovered features and coverage").set_defaults(func=cmd_features)
    sub.add_parser("scenarios", help="list scenarios").set_defaults(func=cmd_scenarios)
    run = sub.add_parser("run", help="run the baseline suite")
    run.add_argument("--scenario", action="append", help="scenario id or prefix (repeatable)")
    run.set_defaults(func=cmd_run)
    sub.add_parser("mutate", help="mutation testing").set_defaults(func=cmd_mutate)
    rep = sub.add_parser("repair", help="reproduce, checkpoint and verify repairs")
    rep.add_argument("--mutant", help="repair one defect (default: all)")
    rep.set_defaults(func=cmd_repair)
    rp = sub.add_parser("replay", help="replay a recorded execution")
    rp.add_argument("result_id", type=int)
    rp.set_defaults(func=cmd_replay)
    cp = sub.add_parser("compare", help="diff a failing trace against the last passing trace")
    cp.add_argument("result_id", type=int)
    cp.set_defaults(func=cmd_compare)
    bg = sub.add_parser("bugs", help="list bugs")
    bg.add_argument("--status", choices=["open", "verified_fixed"], default=None)
    bg.set_defaults(func=cmd_bugs)
    pf = sub.add_parser("perf", help="performance regression check")
    pf.add_argument("--update-baseline", action="store_true")
    pf.set_defaults(func=cmd_perf)
    rr = sub.add_parser("report", help="write a Markdown report")
    rr.add_argument("--out")
    rr.set_defaults(func=cmd_report)
    db = sub.add_parser("dashboard", help="write the HTML dashboard")
    db.add_argument("--out")
    db.set_defaults(func=cmd_dashboard)
    sub.add_parser("cycle", help="full autonomous cycle").set_defaults(func=cmd_cycle)
    sub.add_parser("platforms", help="list platform adapters and planned platforms").set_defaults(func=cmd_platforms)
    pl = sub.add_parser("pipeline", help="build, launch and test a project with its platform adapter")
    pl.add_argument("project_dir", help="project directory")
    pl.add_argument("--platform", help="adapter name (default: detect from marker files)")
    pl.set_defaults(func=cmd_pipeline)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    try:
        return int(args.func(args) or 0)
    except AdapterError as exc:
        print(f"adapter error: {exc}", file=sys.stderr)
        return 2
