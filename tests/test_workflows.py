"""End-to-end tests of the laboratory workflows against the demo shop."""

import tempfile
import unittest
from pathlib import Path

from labsandbox.adapters import load_adapter
from labsandbox.debugger import compare_with_passing, replay
from labsandbox.faults import apply_mutation, load_module_from_source
from labsandbox.mutation import run_mutation_testing
from labsandbox.repair import repair_mutant
from labsandbox.report import dashboard_html, markdown_report
from labsandbox.perf import compare, medians_from_results
from labsandbox.store import Store
from labsandbox.health import check_health


class DemoWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="labwf-"))
        cls.store = Store(cls.tmp / "wf.db")
        cls.adapter = load_adapter("lab_suites.shop_project")
        cls.lab = cls.adapter.build(cls.store)

    @classmethod
    def tearDownClass(cls):
        cls.store.close()

    def test_health_gate_is_green_for_demo(self):
        report = check_health(runner=self.lab.runner, registry=self.lab.registry,
                              scenarios=self.lab.scenarios, module=self.lab.module, store=self.store)
        self.assertTrue(report.ok, report.problems)
        self.assertEqual(report.canaries["canary.must_fail"], "fail")

    def test_registry_discovers_every_public_method(self):
        public = {n for n in dir(self.lab.module.Shop) if not n.startswith("_") and callable(getattr(self.lab.module.Shop, n))}
        self.assertEqual(set(self.lab.registry.names()), public)

    def test_baseline_is_green(self):
        summary = self.lab.runner.run_suite(self.lab.scenarios, self.lab.module, kind="baseline")
        self.assertTrue(summary.passed, [(r.scenario_id, r.error_message) for r in summary.failures()])

    def test_replay_reproduces_a_failing_mutant_exactly(self):
        op = next(o for o in self.adapter.mutation_operators if o.name == "discount_rounds_down")
        mutant_module = load_module_from_source(apply_mutation(self.lab.source, op), filename="<m>")
        summary = self.lab.runner.run_suite([s for s in self.lab.scenarios if s.id.startswith("unit.pricing")],
                                            mutant_module, mutant=op.name, kind="mutation")
        failing = summary.failures()
        self.assertTrue(failing)
        scenarios = {s.id: s for s in self.lab.scenarios}

        def module_for(mutant):
            return mutant_module
        report = replay(self.store, self.lab.runner, scenarios, module_for, failing[0].result_id)
        self.assertTrue(report.reproduced)
        self.assertTrue(report.trace_identical, report.differences[:5])
        diff = compare_with_passing(self.store, failing[0].result_id)
        self.assertTrue(diff)

    def test_repair_finds_and_verifies_a_reachable_defect(self):
        # discount_rounds_down is within the generic edit vocabulary (rounding-mode tier).
        # The search must be verified by the suite on two seeds and re-certified in isolation.
        op = next(o for o in self.adapter.mutation_operators if o.name == "discount_rounds_down")
        isolated = self.adapter.build(isolation="subprocess")
        with tempfile.TemporaryDirectory() as ws:
            outcome = repair_mutant(self.lab, op, workspace=Path(ws), patch_dir=Path(ws) / "patches",
                                    certify_lab=isolated)
            self.assertTrue(outcome.reproduced)
            self.assertTrue(outcome.repaired, outcome.notes)
            self.assertIn("isolated re-certification: passed", outcome.notes)
            self.assertEqual(outcome.accepted.source, self.lab.source)  # restored exactly
            self.assertTrue(Path(outcome.patch_path).read_text().startswith("---"))
            self.assertTrue(Path(outcome.checkpoint_dir, "shop.broken.py").exists())
        bugs = [b for b in self.store.bugs() if b["mutant"] == "discount_rounds_down"]
        self.assertTrue(bugs and all(b["status"] == "verified_fixed" for b in bugs))

    def test_repair_api_does_not_receive_the_injected_operator(self):
        import inspect
        from labsandbox.repair import repair_source
        self.assertNotIn("op", inspect.signature(repair_source).parameters)

    def test_mutation_score_is_complete_for_demo(self):
        report = run_mutation_testing(self.lab, run_seed=0)
        self.assertEqual(report.baseline_failures, [])
        survivors = [o.operator.name for o in report.valid_mutants if not o.killed]
        self.assertEqual(survivors, [], "every deliberate defect must be detected")
        self.assertEqual(len(report.valid_mutants), len(self.adapter.mutation_operators))

    def test_reports_render_from_real_data(self):
        self.lab.runner.run_suite(self.lab.scenarios, self.lab.module, kind="baseline")
        text = markdown_report(self.store, self.lab.registry)
        self.assertIn("PASSED", text)
        page = dashboard_html(self.store, self.lab.registry, system={"cpu_count": 1})
        self.assertIn("Autonomous laboratory dashboard", page)

    def test_perf_regression_detection(self):
        current = {"a": 100.0, "b": 10.0}
        baseline = {"a": 50.0, "b": 9.0}
        regs = compare(current, baseline)
        self.assertEqual([r["scenario_id"] for r in regs], ["a"])  # b's +1ms is below the noise floor

    def test_medians_ignore_failed_executions(self):
        rows = [{"scenario_id": "a", "status": "pass", "duration_ms": 1.0},
                {"scenario_id": "a", "status": "fail", "duration_ms": 999.0},
                {"scenario_id": "a", "status": "pass", "duration_ms": 3.0}]
        self.assertEqual(medians_from_results(rows), {"a": 2.0})


if __name__ == "__main__":
    unittest.main()
