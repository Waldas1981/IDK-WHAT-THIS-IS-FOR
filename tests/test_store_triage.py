import unittest

from labsandbox.model import ScenarioResult
from labsandbox.triage import fingerprint, severity_for
from tests.support import temp_store


def make_result(run_id="r1", status="fail", message="expected 3, got 4", mutant=None, trace=None):
    return ScenarioResult(run_id=run_id, scenario_id="s.one", iteration=0, seed=5, status=status,
                          duration_ms=1.5, checks=2, features=("f",), kind="unit", tags=("essential",),
                          mutant=mutant, error_type="CheckFailed", error_message=message,
                          trace=trace or [])


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.store = temp_store()
        self.store.start_run("r1", project="p", seed=0, mutant=None, kind="baseline")

    def test_results_round_trip_and_stats(self):
        rid = self.store.record_result(make_result(status="pass", message=None))
        row = self.store.get_result(rid)
        self.assertEqual(row["status"], "pass")
        self.assertEqual(row["tags"], ["essential"])
        self.assertEqual(self.store.last_passing_result("s.one")["result_id"], rid)

    def test_secrets_never_reach_the_database(self):
        from labsandbox.observer import Observer
        obs = Observer()
        obs.event("login", password="very-secret-pw", token="tok-123")
        rid = self.store.record_result(make_result(trace=obs.events))
        raw = self.store._conn.execute("SELECT trace FROM results WHERE result_id=?", (rid,)).fetchone()[0]
        self.assertNotIn("very-secret-pw", raw)
        self.assertNotIn("tok-123", raw)

    def test_same_failure_updates_one_bug_and_regression_reopens_it(self):
        r1 = make_result()
        r1.result_id = self.store.record_result(r1)
        fp = self.store.record_failure(r1, "high")
        self.store.set_bug_status(fp, "verified_fixed", root_cause="x", fix_note="y")
        self.store.start_run("r2", project="p", seed=0, mutant=None, kind="baseline")
        r2 = make_result(run_id="r2")
        r2.result_id = self.store.record_result(r2)
        self.assertEqual(self.store.record_failure(r2, "high"), fp)
        bug = self.store.get_bug(fp)
        self.assertEqual(bug["occurrences"], 2)
        self.assertEqual(bug["status"], "open", "a failure after a verified fix must reopen the bug")

    def test_integrity_check_passes_on_fresh_database(self):
        self.assertTrue(self.store.integrity_check())

    def test_features_are_persisted(self):
        self.store.save_features([{"name": "f", "dependencies": ["g"], "scenarios": ["s"]}])
        self.assertEqual(self.store.features()[0]["dependencies"], ["g"])


class TriageTests(unittest.TestCase):
    def test_fingerprint_is_stable_and_normalises_numbers(self):
        a = fingerprint(mutant=None, scenario_id="s", status="fail", error_type="E", message="index 3")
        b = fingerprint(mutant=None, scenario_id="s", status="fail", error_type="E", message="index 7")
        c = fingerprint(mutant="m", scenario_id="s", status="fail", error_type="E", message="index 3")
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_severity_mapping(self):
        self.assertIsNone(severity_for("pass", ("essential",)))
        self.assertEqual(severity_for("fail", ("integrity",)), "critical")
        self.assertEqual(severity_for("error", ("integrity", "essential")), "critical")  # integrity wins
        self.assertEqual(severity_for("error", ()), "high")
        self.assertEqual(severity_for("timeout", ()), "high")
        self.assertEqual(severity_for("inconclusive", ()), "low")
        self.assertEqual(severity_for("fail", ("essential",)), "high")
        self.assertEqual(severity_for("fail", ()), "medium")


if __name__ == "__main__":
    unittest.main()
