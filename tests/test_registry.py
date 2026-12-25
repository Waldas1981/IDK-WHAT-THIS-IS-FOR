import unittest

from labsandbox.registry import Feature, FeatureRegistry, RegistryError
from tests.support import toy_module


class Widget:
    def public_a(self):
        """Documented from docstring."""

    def public_b(self):
        pass

    def _private(self):
        pass


class RegistryTests(unittest.TestCase):
    def test_discovers_public_methods_only(self):
        reg = FeatureRegistry()
        names = reg.discover_class(Widget, {"public_a": {"description": "A"}})
        self.assertEqual(sorted(names), ["public_a", "public_b"])
        self.assertNotIn("_private", reg)
        self.assertEqual(reg.get("public_a").description, "A")
        self.assertEqual(reg.get("public_b").documented, False)

    def test_duplicate_registration_is_rejected(self):
        reg = FeatureRegistry()
        reg.register(Feature("f"))
        with self.assertRaises(RegistryError):
            reg.register(Feature("f"))

    def test_linking_unknown_feature_is_an_error_not_a_silent_skip(self):
        reg = FeatureRegistry()
        reg.register(Feature("f"))
        with self.assertRaises(RegistryError):
            reg.link("scenario.x", ["f", "missing"])

    def test_validate_reports_unknown_dependency_cycles_and_untested(self):
        reg = FeatureRegistry()
        reg.register(Feature("a", dependencies=("b",)))
        reg.register(Feature("b", dependencies=("a",)))
        reg.register(Feature("c", dependencies=("ghost",)))
        problems, warnings = reg.validate()
        self.assertTrue(any("ghost" in p for p in problems))
        self.assertTrue(any("cycle" in p for p in problems))
        self.assertTrue(any("a has no linked test scenario" in w for w in warnings))

    def test_coverage_counts_features_exercised_by_executed_scenarios(self):
        reg = FeatureRegistry()
        reg.register(Feature("a"))
        reg.register(Feature("b"))
        reg.link("s1", ["a"])
        cov = reg.coverage(["s1"])
        self.assertEqual(cov["covered"], ["a"])
        self.assertEqual(cov["uncovered"], ["b"])
        self.assertEqual(cov["percent"], 50.0)

    def test_toy_module_registers_its_feature(self):
        reg = FeatureRegistry()
        reg.discover_class(toy_module().App, {})
        self.assertIn("inc", reg)


if __name__ == "__main__":
    unittest.main()
