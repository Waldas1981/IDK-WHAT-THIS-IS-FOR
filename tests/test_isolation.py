"""Isolation guarantees: hard kill, crash-as-error, memory cap, and clean pass in a child process."""

import unittest
from unittest import mock

from labsandbox import isolation
from labsandbox.isolation import SubprocessExecutor
from tests.isolation_fixture import SCENARIOS

FIXTURE = "tests.isolation_fixture"
SHOP_SOURCE = open("demo_app/shop.py", encoding="utf-8").read()
SCEN = {s.id: s for s in SCENARIOS}


def _run(source: str, scenario_id: str = "fixture.ok", memory_mb: int = isolation.DEFAULT_MEMORY_MB):
    executor = SubprocessExecutor(FIXTURE, memory_mb=memory_mb)
    return executor.execute(SCEN[scenario_id], source=source, seed=1, iteration=0, mutant=None,
                            run_id="test", collect_coverage=False)


class IsolationTests(unittest.TestCase):
    def test_clean_scenario_passes_in_child_process(self):
        result = _run(SHOP_SOURCE)
        self.assertEqual(result.status, "pass", result.error_message)
        self.assertEqual(result.checks, 1)

    def test_hanging_import_is_killed_by_parent(self):
        # The worker never reaches the scenario: module import loops forever.
        # The parent must kill it after timeout + grace, and must not report a pass.
        hostile = "while True:\n    pass\n"
        with mock.patch.object(isolation, "GRACE_S", 1.0):
            result = _run(hostile)
        self.assertEqual(result.status, "timeout")
        self.assertEqual(result.error_type, "TimeoutError")
        self.assertIn("killed", result.error_message)

    def test_crashing_worker_is_an_error_not_a_pass(self):
        crashing = "import os\nos._exit(3)\n"
        result = _run(crashing)
        self.assertEqual(result.status, "error")
        self.assertEqual(result.error_type, "WorkerFailure")
        self.assertIn("exit 3", result.error_message)

    def test_exit_without_result_is_an_error_not_a_pass(self):
        # A module that prints a fake result line must not be accepted without the worker's own JSON envelope
        # being produced by a successful run. Here the module itself makes the worker exit non-zero.
        result = _run("raise SystemExit(0)\n")
        self.assertIn(result.status, ("error",))
        self.assertEqual(result.error_type, "WorkerFailure")

    def test_memory_cap_stops_a_runaway_allocation(self):
        # Under a 256 MB address-space cap the ~900 MB allocation fails with MemoryError (an error, not a pass).
        capped = _run(SHOP_SOURCE, scenario_id="fixture.allocate", memory_mb=256)
        self.assertEqual(capped.status, "error")
        self.assertEqual(capped.error_type, "MemoryError")
        # Control: the same scenario passes when the cap is large enough, so the cap is the cause.
        uncapped = _run(SHOP_SOURCE, scenario_id="fixture.allocate", memory_mb=2048)
        self.assertEqual(uncapped.status, "pass", uncapped.error_message)

class IsolatedShopTests(unittest.TestCase):
    """Regression: the isolated executor must work through the real mutation and baseline paths."""

    @classmethod
    def setUpClass(cls):
        from labsandbox.adapters import load_adapter
        cls.adapter = load_adapter("lab_suites.shop_project")  # sets adapter_module, as the CLI does
        cls.iso = cls.adapter.build(isolation="subprocess")
        cls.thr = cls.adapter.build()

    def test_full_shop_baseline_matches_in_process(self):
        iso = self.iso.runner.run_suite(self.adapter.scenarios, None, source=self.iso.source, persist=False)
        thr = self.thr.runner.run_suite(self.adapter.scenarios, self.thr.module, source=self.thr.source,
                                        persist=False)
        self.assertEqual(iso.counts()["pass"], len(self.adapter.scenarios))
        self.assertEqual({r.scenario_id: r.status for r in iso.results},
                         {r.scenario_id: r.status for r in thr.results})

    def test_mutation_path_works_when_isolated(self):
        from labsandbox.mutation import run_mutant_suite
        op = next(o for o in self.adapter.mutation_operators if o.name == "vat_dropped")
        summary = run_mutant_suite(self.iso, op, run_seed=0)
        self.assertTrue(summary.failures(), "vat_dropped must be detected through isolated execution")


if __name__ == "__main__":
    unittest.main()
