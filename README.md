# IDK-WHAT-THIS-IS-FOR — autonomous testing laboratory

A reusable laboratory that discovers a project's features, simulates users, runs
seeded scenarios, injects faults, detects seeded defects (mutation testing),
verifies repairs, and reports evidence. It is demonstrated on a small demo
online shop (`demo_app/`).

Architecture, the coverage matrix against the requested scope, and known limitations are in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Quick start

Requires Python 3.11+. No third-party dependencies.

```bash
python3 -m labsandbox health      # verify the laboratory itself (canaries, wiring, database)
python3 -m labsandbox features    # discovered features and coverage
python3 -m labsandbox run         # baseline suite: exit 0 only if every execution passes
python3 -m labsandbox mutate      # seeded-defect detection (mutation score)
python3 -m labsandbox repair      # reproduce -> checkpoint -> candidate fix -> verify, for every defect
python3 -m labsandbox cycle       # all of the above, then reports
python3 -m labsandbox replay 123  # replay a recorded execution and check it is identical
python3 -m labsandbox compare 123 # diff a failing trace against the last passing trace
python3 -m labsandbox bugs        # bug database
python3 -m labsandbox perf --update-baseline   # store performance baseline; later runs compare against it
python3 -m labsandbox report      # reports/latest.md
python3 -m labsandbox dashboard   # reports/dashboard.html (static, read-only)
```

Tests for the laboratory and the demo app:

```bash
python3 -m unittest discover -s tests -t .
```

Generated state (`.labsandbox/`, `reports/`) is git-ignored.

## Registering a project

A project is a source file plus a `PROJECT` adapter (see `lab_suites/shop_project.py`):

```python
PROJECT = ProjectAdapter(
    name="my-project",
    source_path="path/to/module.py",     # loaded from source; the file is never modified
    app_class_name="App",                # public methods become features automatically
    scenarios=SCENARIOS,                 # Scenario(id, func, features=(...), kind=..., tags=...)
    feature_docs={...},                  # optional descriptions and dependencies
    mutation_operators=MUTATIONS,        # optional: exact-text defects used to measure detection
)
```

Then run with `python3 -m labsandbox --project my_suites.my_project run`.

## Results at the time of writing

Recorded by `python3 -m labsandbox cycle` (see `docs/evidence/`):

- Health gate: OK, all four canaries behaved as expected.
- Baseline: 32 of 32 executions passed across 16 features (100% feature coverage).
- Seeded defects: 12 of 12 detected by the suite.
- Repairs: 5 of 12 seeded defects repaired by a generic edit search verified by the full suite (one restores the original exactly, four are equivalent alternatives); 7 remain open. Patches are written to `reports/repairs/`. See `docs/ARCHITECTURE.md` section 4.
- Laboratory self-tests: 70 unit and workflow tests pass.

Limitations, including what is not implemented and what the repair step can and cannot do, are in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
