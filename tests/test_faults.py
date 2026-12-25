import random
import unittest

from labsandbox.faults import (FaultInjector, MutationError, MutationOperator, apply_mutation,
                               load_module_from_source, revert_mutation)

OP = MutationOperator("m", "d", "logic", "x = 1", "x = 2")


class FaultInjectorTests(unittest.TestCase):
    def test_raise_mode_raises_and_counts(self):
        inj = FaultInjector("raise", exc=TimeoutError)
        with self.assertRaises(TimeoutError):
            inj()
        self.assertEqual((inj.calls, inj.failures), (1, 1))

    def test_fail_first_n_recovers(self):
        inj = FaultInjector("fail_first_n", fail_count=2, value="ok")
        for _ in range(2):
            with self.assertRaises(ConnectionError):
                inj()
        self.assertEqual(inj(), "ok")

    def test_flaky_is_reproducible_with_same_seed(self):
        def outcomes(seed):
            inj = FaultInjector("flaky", rng=random.Random(seed))
            out = []
            for _ in range(20):
                try:
                    inj()
                    out.append(True)
                except ConnectionError:
                    out.append(False)
            return out
        self.assertEqual(outcomes(7), outcomes(7))

    def test_slow_mode_uses_injected_sleep(self):
        slept = []
        inj = FaultInjector("slow", delay_s=0.25, sleep=slept.append)
        inj()
        self.assertEqual(slept, [0.25])

    def test_invalid_configuration_is_rejected(self):
        with self.assertRaises(ValueError):
            FaultInjector("explode")
        with self.assertRaises(ValueError):
            FaultInjector("flaky")  # no rng: would not be reproducible


class ProjectMutationOperatorTests(unittest.TestCase):
    def test_every_project_operator_applies_once_and_reverts_exactly(self):
        from labsandbox.adapters import load_adapter
        project = load_adapter("lab_suites.shop_project")
        source = project.read_source()
        for op in project.mutation_operators:
            with self.subTest(operator=op.name):
                mutated = apply_mutation(source, op)
                self.assertNotEqual(mutated, source)
                self.assertEqual(revert_mutation(mutated, op), source)
                load_module_from_source(mutated)  # mutant must still be valid Python


class MutationTests(unittest.TestCase):
    def test_apply_requires_exactly_one_match(self):
        self.assertEqual(apply_mutation("x = 1\n", OP), "x = 2\n")
        with self.assertRaises(MutationError):
            apply_mutation("y = 0\n", OP)
        with self.assertRaises(MutationError):
            apply_mutation("x = 1\nx = 1\n", OP)

    def test_revert_restores_original(self):
        mutated = apply_mutation("x = 1\n", OP)
        self.assertEqual(revert_mutation(mutated, OP), "x = 1\n")

    def test_loaded_module_supports_dataclasses(self):
        src = "from __future__ import annotations\nfrom dataclasses import dataclass\n@dataclass\nclass P:\n    a: int = 1\n"
        module = load_module_from_source(src)
        self.assertEqual(module.P().a, 1)


if __name__ == "__main__":
    unittest.main()
