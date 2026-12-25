# Architecture and status

## 1. Module map

```
labsandbox/                 the laboratory (project-independent engine)
  observer.py     expectations, event traces, secret redaction           (no internal deps)
  registry.py     feature discovery, dependency validation, coverage     (no internal deps)
  faults.py       FaultInjector, MutationOperator, module loading         (no internal deps)
  model.py        Scenario, Context, ScenarioResult                      -> observer
  triage.py       failure fingerprints, severity                         (no internal deps)
  store.py        SQLite results, bugs, features, perf samples           -> model, triage
  runner.py       seeded, time-limited execution, bug recording          -> model, observer, registry, store, triage
  isolation.py   runs each scenario in a child process: hard kill on timeout, memory cap, crash-as-error
  worker.py     child-process entry point for isolation.py (JSON request on stdin, result on stdout)
  selfcheck.py    canary scenarios with known outcomes                   -> model
  health.py       health gate                                            -> runner, registry, store, selfcheck
  simulation.py   virtual users, personalities, data-integrity invariants -> observer
  mutation.py     mutation testing (kill = fails something baseline passes) -> adapters, faults, runner
  repair.py       reproduce -> triage -> checkpoint -> candidate -> verify -> patch -> mutation, triage
  debugger.py     replay and trace comparison                            -> runner, store
  perf.py         baselines, regression rule, host metrics               (no internal deps)
  report.py       Markdown report and static HTML dashboard              -> perf, registry, store
  adapters.py     ProjectAdapter protocol and Lab wiring                 -> faults, model, registry, runner, store
  cli.py          command line                                           -> everything above
lab_suites/                 project registrations (one adapter per project)
  shop_scenarios.py  scenarios for the demo shop (unit, integration, e2e, property, fuzz, simulation, stress)
  shop_project.py    feature documentation, 12 seeded defects, PROJECT adapter
demo_app/shop.py            system under test (in-memory online shop)
tests/                      laboratory self-tests and demo-app tests (unittest, stdlib only)
```

Dependency rule: the engine never imports a project. Projects depend on the engine only through `ProjectAdapter`.

## 2. Execution flow

1. **Load**: `ProjectAdapter.build()` executes the source file as a fresh module. The file on disk is never modified.
2. **Discover**: public methods of the application class become features. Undocumented or unlinked features are reported as warnings.
3. **Link**: each scenario declares the features it exercises. Unknown features raise an error during wiring.
4. **Health gate**: wiring, registry structure, database integrity and four canaries must pass. Canaries are scenarios with known outcomes (fail, error, no expectations, pass). If the engine reports them incorrectly, every other result is untrustworthy, so the cycle stops.
5. **Run**: each scenario runs in a worker thread with a timeout, a seed derived from `(run seed, scenario id, iteration)`, and a redacted event trace. Outcomes are `pass`, `fail` (expectation not met), `error` (crash), `timeout`, or `inconclusive` (no expectation made). Only all-`pass` counts as a passing run, so an empty or unchecked run cannot pass.
6. **Triage**: failures get a fingerprint (digits normalised) and a severity: integrity or security failures are critical; crashes and timeouts high; essential-feature failures high; inconclusive low; others medium.
7. **Record**: runs, results, traces, bugs, features and timing go to SQLite. Passwords and tokens are redacted before storage.
8. **Diagnose**: `replay` re-runs a recorded execution with the same seed and mutant and compares traces. `compare` diffs a failing trace against the last passing one.
9. **Mutate**: each seeded defect is applied as an exact-text replacement that must match exactly once. A defect is killed when a scenario fails that passed on the baseline.
10. **Repair**: see section 4.
11. **Report**: Markdown report and static dashboard, built only from stored evidence and host metrics.

## 3. Virtual users

Eight personalities (`normal`, `inexperienced`, `advanced`, `rapid`, `unpredictable`, `edge_case`, `invalid_input`, `stress`) drive several concurrent sessions through random action sequences. They vary action weights, invalid-input rate, boundary-value rate and repeat rate. After every step, data-integrity invariants are checked: no negative stock, inventory conservation (`initial - stock == units sold`), and order totals consistent with their components. These are scripted testing profiles, not people, and all randomness is seeded.

## 4. Repair workflow: what it does and does not do

The repair never receives the injected operator. Its inputs are the broken source text and the scenario suite.

1. **Reproduce**: run the full suite on the broken source with per-line coverage.
2. **Localise**: Ochiai spectrum-based fault localisation over executed lines. Ties are broken by fewer executions in passing scenarios.
3. **Search**: generic edit tiers, cheapest first across all ranked lines: relational, boolean, negation, literal flips, operand deletion, arithmetic, integer constants, rounding modes (tier 1); variable substitution from names in scope (tier 2); assignment-value and statement donors from nearby code (tier 3). Every candidate must compile.
4. **Verify**: a candidate is accepted only if the full suite passes on the baseline seed and on a held-out seed. Rejected candidates usually stop after one scenario because scenarios that failed on the broken source run first.
5. **Certify**: the accepted candidate is re-run through isolated child processes (`isolation.py`).
6. **Checkpoint**: broken and repaired sources and a unified diff are written under `.labsandbox/checkpoints/` and `reports/repairs/`. The repository file is never overwritten.

**Measured result** (`docs/evidence/repair-results.txt`, seed 0, budget 3000 candidates per defect, search and certification isolated):
5 of 12 defects repaired. One repair restores the original source exactly (`discount_rounds_down`). The other four are alternative edits that pass the suite on two seeds: `stock_check_off_by_one` (`>=` instead of `>`, equivalent on integers), `coupon_expiry_inverted`, `checkout_stock_not_committed` (uses `qty` but keeps the stale comment), and `checkout_skips_stock_recheck` (`or` instead of `and`). Seven defects remain open. Their fixes need code that the edit vocabulary cannot express, such as inserting a clause (`negative_quantity_accepted`, `username_not_validated`, `remove_crashes_on_non_string`), inserting an expression (`login_accepts_any_password`, `plaintext_password_storage`, `vat_dropped`), or inserting a raise (`declined_payment_still_orders`).

**Limitations:** an accepted repair is verified by the suite, not proven correct, and it can overfit the scenarios. The defects were written knowing the tests, so the search is evaluated on the same suite it optimises against. The score is not a measure of repair capability on unknown defects.


## 5. Scoring

No universal quality percentage is reported. The report states each figure with its basis:

- **Feature coverage** = features linked to at least one executed scenario / registered features (16/16 at the time of writing). It measures reach, not correctness.
- **Mutation score** = seeded defects killed / valid seeded defects (12/12). It measures detection power on the defect catalogue, not coverage of unknown defects.
- **Executions passed** = passing executions / executions in the baseline run.
- **Severity counts** come directly from the bug database.

## 6. Status against the requested scope

| Requested area | Status | Evidence / note |
|---|---|---|
| Feature discovery and registry | Implemented | Introspects public methods; flags undocumented and untested features. |
| Feature simulation and unusual conditions | Partial | Scenarios cover invalid, boundary and hostile inputs, flaky and failing dependencies. |
| Virtual users and personalities | Implemented | 8 personalities, multiple sessions, invariant checks after each step. |
| Environment simulation (slow network, memory, CPU) | Not implemented | Only in-process failure injection exists. No OS-level resource limits. |
| Test runner with seeds, timeouts, redaction | Implemented | Timeouts abandon the worker thread; Python cannot kill threads. |
| Health and self-testing of the laboratory | Implemented | Canaries, wiring checks, DB integrity; 70 tests. |
| Bug detection and triage | Implemented | Fingerprints, severity, bug database with reopen-on-regression. |
| Repair workflow | Partial | Generic edit search verified by the suite; 5 of 12 seeded defects repaired (section 4). |
| Regression testing | Partial | Every run is a full regression of the registered suite. No selective regression or baseline diff of results across runs. |
| Mutation testing | Implemented | 12 seeded defects. Attribution is broad: a defect that breaks login also fails scenarios that log in. |
| Property-based and fuzz testing | Implemented (basic) | Seeded oracle property test and 300-input fuzz. No shrinking. |
| Stress and load testing | Partial | Sequential stress only. No concurrent load or throughput measurement. |
| Security testing | Partial | Plaintext-password scan, auth bypass, input fuzzing. No dependency or configuration scanning. |
| Time-travel debugging | Partial | Seeded replay with identical-trace check and passing/failing diff. No stepwise state inspection. |
| Performance baselines and regression rule | Implemented | Median per scenario; regression needs ratio above 1.5x and more than 5 ms. Baseline must be created explicitly. |
| Host monitoring | Partial | Load average, memory, disk from /proc at dashboard generation. No time series. |
| Dashboard | Partial | Static, read-only HTML. Start/stop/pause controls are CLI commands, not a live UI. |
| Reports | Implemented | Markdown and HTML, built only from stored evidence. |
| Browser, visual and accessibility testing | Not implemented | No browser in this environment; the demo is a library, not a UI. |
| Continuous integration and deployment | Not implemented | No pipeline configuration. |
| Multi-agent team | Not implemented as separate agents | Roles exist as modules (architect, reviewer, verifier are not separate processes). The verifier separation is the health gate and the repair gate, which are independent of the code under test. |
| Intelligent scenario generation | Not implemented | Scenarios are hand-written. Generated inputs use boundary and random values only. |
| Independent verification | Partial | Repairs are gated by the full suite; the suite itself is checked by canaries and self-tests. |
| Engineering quality scoring | Partial | Only the transparent figures in section 5. No composite score, by design. |

## 7. Known limitations

- **Thread timeouts**: a hung scenario is reported as timeout, but its worker thread keeps running as a daemon. Long-hung scenarios accumulate CPU use within one process.
- **Attribution in mutation testing**: a mutant is credited with a kill if any scenario that passed on the baseline fails under it. Downstream effects are counted, so kills show detection, not which test pinpointed the defect.
- **Database growth**: each execution stores its full trace. A full cycle is roughly 40 MB in `.labsandbox/results.db`. There is no pruning command yet.
- **Single process**: scenarios share the interpreter. Process-level isolation and resource limits are not implemented.
- **Seeds are reproducible only for the same code**: changing the application changes traces, so replay fails for old records. This is detected and reported rather than hidden.
- **Demo application**: an in-memory library with no network, database or UI. Its password hashing uses PBKDF2 with 20,000 iterations for test speed; production would need more.

## 8. Reproducing the evidence

`docs/evidence/cycle-output.txt` was re-recorded after the repair rewrite (exit 1 because seven defects remain open; the CLI reports that as a failure by design). A full `cycle` took about 35 minutes in the recorded run because each repair search runs isolated child processes. `docs/evidence/repair-results.txt` is the separate repair run with the same outcomes.

```bash
python3 -m unittest discover -s tests -t .   # 70 tests, about 55 s (includes a full mutation sweep)
python3 -m labsandbox cycle                  # about 100 s; writes reports/ and .labsandbox/
```

`docs/evidence/cycle-output.txt` is the console output of the cycle at the time of the last recorded run.
