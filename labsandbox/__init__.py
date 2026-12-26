"""Autonomous software-testing laboratory.

Modules
- observer:   expectations, event traces and secret redaction
- registry:   feature discovery, dependencies and coverage
- model:      Scenario, Context and ScenarioResult data types
- runner:     seeded, time-limited scenario execution
- simulation: virtual users with testing personalities and data-integrity invariants
- faults:     fault injection, mutation operators and module loading
- mutation:   mutation testing against the baseline suite
- repair:     reproduce -> checkpoint -> candidate fix -> verify workflow
- debugger:   replay and comparison of recorded executions
- store:      SQLite results database
- triage:     failure fingerprints and severity classification
- perf:       performance baselines and system metrics
- health:     self-checks, including canary scenarios that must fail
- report:     Markdown reports and static HTML dashboard
- adapters:   project adapter protocol used to register new projects
- cli:        command-line entry point
"""

__version__ = "0.1.0"
