import random
import unittest

from labsandbox.observer import Observer
from labsandbox.simulation import PERSONALITIES, Simulation
from labsandbox.adapters import load_adapter


def _module():
    return load_adapter("lab_suites.shop_project").build().module


class SimulationTests(unittest.TestCase):
    def test_every_personality_is_well_formed(self):
        self.assertEqual(len(PERSONALITIES), 8)
        for p in PERSONALITIES.values():
            self.assertTrue(0 <= p.invalid_rate <= 1 and 0 <= p.boundary_rate <= 1 and 0 <= p.repeat_rate <= 1)
            self.assertTrue(all(w >= 0 for _, w in p.weights))
            self.assertTrue(sum(w for _, w in p.weights) > 0)

    def test_each_personality_runs_without_invariant_violations(self):
        module = _module()
        for name, personality in PERSONALITIES.items():
            with self.subTest(personality=name):
                obs = Observer()
                sim = Simulation(module, random.Random(11), obs)
                counters = sim.run(personality)
                self.assertGreater(counters["accepted"] + counters["rejected"], 0)
                self.assertEqual(sim.invariant_violations(), [])

    def test_same_seed_gives_same_outcome(self):
        module = _module()
        a = Simulation(module, random.Random(3), Observer()).run(PERSONALITIES["rapid"])
        b = Simulation(module, random.Random(3), Observer()).run(PERSONALITIES["rapid"])
        self.assertEqual(a, b)

    def test_invariants_detect_silent_stock_corruption(self):
        module = _module()
        sim = Simulation(module, random.Random(1), Observer())
        sim.shop._products["SKU-MUG"].stock = -4  # simulate data corruption behind the API
        violations = sim.invariant_violations()
        self.assertTrue(any("negative stock" in v for v in violations))
        self.assertTrue(any("inventory mismatch" in v for v in violations))

    def test_invariant_failure_fails_the_check(self):
        from labsandbox.observer import CheckFailed
        module = _module()
        sim = Simulation(module, random.Random(1), Observer())
        sim.shop._products["SKU-MUG"].stock = 999
        with self.assertRaises(CheckFailed):
            sim.check_invariants(0)


if __name__ == "__main__":
    unittest.main()
