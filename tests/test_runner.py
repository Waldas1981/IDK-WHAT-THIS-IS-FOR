import unittest
from unittest import mock

from labsandbox.health import check_health
from labsandbox.model import Scenario
from labsandbox.observer import Observer
from labsandbox.runner import derive_seed
from tests.support import scenario, temp_store, toy_module, toy_registry, toy_runner


def _pass(ctx):
    ctx.expect_equal(ctx.app_class().inc(), 1, "first increment")


def _fail(ctx):
    ctx.expect_equal(ctx.app_class().inc(), 2, "wrong expectation")


def _crash(ctx):
    raise KeyError("boom")


def _empty(ctx):
    ctx.event("note", text="makes no expectations")


def _slow(ctx):
    import time
    time.sleep(0.6)
    ctx.check(True, "eventually")


def _random_trace(ctx):
    ctx.event("draw", value=ctx.rng.random())
    ctx.check(True, "drew")


class RunnerOutcomeTests(unittest.TestCase):
    def run_one(self, func, **kw):
        sc = scenario("t." + func.__name__, func, **kw)
        return toy_runner().run_one(sc, toy_module(), seed=1)

    def test_passing_scenario(self):
        self.assertEqual(self.run_one(_pass).status, "pass")

    def test_failed_expectation_is_fail_not_error(self):
        result = self.run_one(_fail)
        self.assertEqual((result.status, result.error_type), ("fail", "CheckFailed"))

    def test_crash_is_error(self):
        result = self.run_one(_crash)
        self.assertEqual((result.status, result.error_type), ("error", "KeyError"))
        self.assertTrue(any(e["kind"] == "exception" for e in result.trace))

    def test_scenario_without_expectations_is_inconclusive_never_pass(self):
        self.assertEqual(self.run_one(_empty).status, "inconclusive")

    def test_hung_scenario_times_out(self):
        result = self.run_one(_slow, timeout_s=0.1)
        self.assertEqual(result.status, "timeout")

    def test_same_seed_gives_identical_trace(self):
        a = self.run_one(_random_trace)
        b = self.run_one(_random_trace)
        self.assertEqual(a.trace, b.trace)

    def test_different_seeds_give_different_draws(self):
        runner = toy_runner()
        sc = scenario("t.rng", _random_trace)
        a = runner.run_one(sc, toy_module(), seed=1)
        b = runner.run_one(sc, toy_module(), seed=2)
        self.assertNotEqual(a.trace[0]["data"]["value"], b.trace[0]["data"]["value"])

    def test_derived_seeds_are_stable_and_fit_sqlite(self):
        self.assertEqual(derive_seed(0, "a", 0), derive_seed(0, "a", 0))
        self.assertNotEqual(derive_seed(0, "a", 0), derive_seed(0, "a", 1))
        self.assertLess(derive_seed(123, "x", 9), 2**63)

    def test_suite_passes_only_when_every_execution_passes(self):
        runner = toy_runner()
        suite = [scenario("t.ok", _pass), scenario("t.bad", _fail)]
        summary = runner.run_suite(suite, toy_module())
        self.assertFalse(summary.passed)
        self.assertEqual(summary.counts()["fail"], 1)

    def test_empty_suite_is_not_a_pass(self):
        summary = toy_runner().run_suite([], toy_module())
        self.assertFalse(summary.passed)

    def test_missing_app_class_is_a_configuration_error(self):
        from labsandbox.runner import RunnerError
        runner = toy_runner()
        runner.app_class_name = "Nope"
        with self.assertRaises(RunnerError):
            runner.run_one(scenario("t.x", _pass), toy_module(), seed=0)

    def test_scenario_definition_validation(self):
        with self.assertRaises(ValueError):
            Scenario("bad id", _pass, ("inc",))
        with self.assertRaises(ValueError):
            Scenario("t.nofeature", _pass, ())
        with self.assertRaises(ValueError):
            Scenario("t.kind", _pass, ("inc",), kind="telepathy")


class SelfTestOfObservationEngine(unittest.TestCase):
    """The laboratory must detect its own broken observation engine."""

    def test_health_fails_when_failed_checks_are_silently_ignored(self):
        def silent_check(self, condition, message, **details):
            return None  # a broken engine that never reports failures
        with mock.patch.object(Observer, "check", silent_check):
            report = check_health(runner=toy_runner(), registry=toy_registry(),
                                  scenarios=[scenario("t.ok", _pass)], module=toy_module())
        self.assertFalse(report.ok)
        self.assertTrue(any("canary.must_fail" in p for p in report.problems))

    def test_health_flags_unlinked_scenario_and_unknown_feature(self):
        orphan = scenario("t.orphan", _pass, features=("ghost",))
        report = check_health(runner=toy_runner(), registry=toy_registry(), scenarios=[orphan],
                              module=toy_module())
        self.assertFalse(report.ok)
        self.assertTrue(any("unregistered feature 'ghost'" in p for p in report.problems))

    def test_health_passes_for_consistent_setup(self):
        store = temp_store()
        registry = toy_registry()
        registry.link("t.ok", ["inc"])
        report = check_health(runner=toy_runner(store), registry=registry,
                              scenarios=[scenario("t.ok", _pass)], module=toy_module(), store=store)
        self.assertTrue(report.ok, report.problems)
        self.assertEqual(report.canaries["canary.must_error"], "error")


if __name__ == "__main__":
    unittest.main()
