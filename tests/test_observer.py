import unittest

from labsandbox.observer import CheckFailed, Observer, REDACTED, redact


class ObserverTests(unittest.TestCase):
    def test_failed_check_raises_check_failed_and_is_recorded(self):
        obs = Observer()
        with self.assertRaises(CheckFailed):
            obs.check(False, "boom", value=3)
        self.assertEqual(obs.checks_failed, 1)
        self.assertEqual(obs.events[-1]["kind"], "check_failed")

    def test_passed_check_counts_and_is_traced(self):
        obs = Observer()
        obs.check(True, "fine")
        obs.expect_equal(2, 2, "two")
        self.assertEqual(obs.checks_passed, 2)
        self.assertEqual([e["kind"] for e in obs.events], ["check_passed", "check_passed"])

    def test_expect_raises_requires_the_exception(self):
        obs = Observer()
        exc = obs.expect_raises(ValueError, int, "x")
        self.assertIsInstance(exc, ValueError)
        with self.assertRaises(CheckFailed):
            obs.expect_raises(ValueError, int, "5")

    def test_expect_raises_lets_unexpected_exceptions_escape_as_crashes(self):
        obs = Observer()
        with self.assertRaises(TypeError):
            obs.expect_raises(ValueError, len, 5)

    def test_secrets_are_redacted_in_traces(self):
        obs = Observer()
        obs.event("login", username="ann", password="hunter2", token="abc")
        data = obs.events[-1]["data"]
        self.assertEqual(data["password"], REDACTED)
        self.assertEqual(data["token"], REDACTED)
        self.assertEqual(data["username"], "ann")
        self.assertNotIn("hunter2", repr(obs.events))

    def test_arbitrary_objects_are_recorded_by_type_only(self):
        class Secretive:
            def __repr__(self):
                return "contains-secret-value"
        self.assertEqual(redact({"thing": Secretive()}), {"thing": "<Secretive>"})


if __name__ == "__main__":
    unittest.main()
