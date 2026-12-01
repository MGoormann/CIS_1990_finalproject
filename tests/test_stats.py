"""Feature: core.

Offline tests for the statistics. Run:  python -m unittest discover tests"""

import math
import unittest

from src.stats import paired_bootstrap_diff, paired_counts, percentile, wilson_interval


class WilsonTests(unittest.TestCase):
    def test_known_value(self):
        lo, hi = wilson_interval(5, 10)  # textbook value: 0.2366 .. 0.7634
        self.assertAlmostEqual(lo, 0.2366, places=4)
        self.assertAlmostEqual(hi, 0.7634, places=4)

    def test_edges(self):
        lo, hi = wilson_interval(0, 10)
        self.assertAlmostEqual(lo, 0.0)
        self.assertGreater(hi, 0.2)  # zero passes still leaves real uncertainty
        lo, hi = wilson_interval(10, 10)
        self.assertAlmostEqual(hi, 1.0)
        self.assertLess(lo, 0.8)  # ten out of ten is still not proof of 100%
        self.assertTrue(all(math.isnan(x) for x in wilson_interval(0, 0)))


class PercentileTests(unittest.TestCase):
    def test_interpolation(self):
        self.assertEqual(percentile([1, 2, 3, 4], 50), 2.5)
        self.assertEqual(percentile([5], 95), 5)
        self.assertAlmostEqual(percentile(list(range(1, 101)), 95), 95.05)


class PairedTests(unittest.TestCase):
    def test_counts(self):
        a = [True, True, False, False]
        b = [True, False, True, False]
        self.assertEqual(
            paired_counts(a, b),
            {"both_pass": 1, "agent_only_pass": 1, "baseline_only_pass": 1, "both_fail": 1},
        )

    def test_bootstrap_identical_systems_is_zero(self):
        a = [True, False, True]
        obs, lo, hi = paired_bootstrap_diff(a, a, n_resamples=200)
        self.assertEqual((obs, lo, hi), (0.0, 0.0, 0.0))

    def test_bootstrap_clear_gain_excludes_zero(self):
        a = [True] * 20
        b = [False] * 20
        obs, lo, hi = paired_bootstrap_diff(a, b, n_resamples=500)
        self.assertEqual(obs, 1.0)
        self.assertGreater(lo, 0)

    def test_bootstrap_is_reproducible(self):
        a = [True, False, True, True, False]
        b = [False, False, True, False, True]
        self.assertEqual(paired_bootstrap_diff(a, b, 300, seed=1), paired_bootstrap_diff(a, b, 300, seed=1))


if __name__ == "__main__":
    unittest.main()
