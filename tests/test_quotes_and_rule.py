"""Feature: core.

Offline tests (no API calls). Run:  python -m unittest discover tests"""

import unittest

from src.pipeline import OutcomeJudgment, align_judgments, decide_recommendation
from src.quotes import check_quotes, quote_in_source

SOURCE = "Students learn “dynamic programming” and graph algorithms.\nThe course   covers sorting—in depth."


class QuoteTests(unittest.TestCase):
    def test_exact_quote(self):
        self.assertTrue(quote_in_source("graph algorithms", SOURCE))

    def test_whitespace_and_typography_ignored(self):
        self.assertTrue(quote_in_source('learn "dynamic programming" and graph', SOURCE))
        self.assertTrue(quote_in_source("covers sorting-in depth", SOURCE))

    def test_reworded_quote_rejected(self):
        self.assertFalse(quote_in_source("students study dynamic programming", SOURCE))

    def test_ellipsis_quote_rejected(self):
        self.assertFalse(quote_in_source("Students learn ... graph algorithms", SOURCE))

    def test_case_is_ignored(self):
        # dev change 2026-11-28: the model capitalized the first word of a real quote
        self.assertTrue(quote_in_source("GRAPH ALGORITHMS", SOURCE))
        self.assertTrue(quote_in_source("The Course covers sorting", SOURCE))

    def test_case_ignored_but_words_still_exact(self):
        self.assertFalse(quote_in_source("graph algorithmic methods", SOURCE))  # reworded
        self.assertFalse(quote_in_source("APPLICATIONS OF GRAPHS", SOURCE))  # invented
        self.assertFalse(quote_in_source("Students LEARN dynamic programming", SOURCE))  # missing quotes/words

    def test_empty_quote_rejected(self):
        self.assertFalse(quote_in_source("   ", SOURCE))

    def test_check_quotes_list(self):
        self.assertEqual(check_quotes(["sorting", "made up"], SOURCE), [True, False])


class AlignTests(unittest.TestCase):
    @staticmethod
    def j(n):
        return OutcomeJudgment(outcome_number=n, verdict="none", rwth_quotes=[], penn_quotes=[], reasoning="")

    def test_reordered_and_missing(self):
        aligned = align_judgments(3, [self.j(3), self.j(1)])
        self.assertEqual([a.outcome_number if a else None for a in aligned], [1, None, 3])

    def test_duplicates_and_out_of_range_ignored(self):
        aligned = align_judgments(2, [self.j(1), self.j(1), self.j(5), self.j(0)])
        self.assertEqual([a.outcome_number if a else None for a in aligned], [1, None])


class RecommendationRuleTests(unittest.TestCase):
    def test_all_full(self):
        self.assertEqual(decide_recommendation(["full", "full"]), "recognize")

    def test_none_covered(self):
        self.assertEqual(decide_recommendation(["none", "none"]), "reject")

    def test_mixed(self):
        self.assertEqual(decide_recommendation(["full", "partial", "none"]), "partial")
        self.assertEqual(decide_recommendation(["full", "none"]), "partial")

    def test_no_outcomes(self):
        self.assertEqual(decide_recommendation([]), "not_enough_information")

    def test_mostly_unverified(self):
        self.assertEqual(decide_recommendation(["unverified", "unverified", "full"]), "not_enough_information")

    def test_minority_unverified_counts_as_gap(self):
        self.assertEqual(decide_recommendation(["full", "full", "unverified"]), "partial")

    # Points rule: full = 1, partial = 0.5, none = 0 (dev change of 2026-11-28)
    def test_one_partial_among_full_is_recognize(self):
        # case01 on dev: 3 full + 1 partial = 0.875 average
        self.assertEqual(decide_recommendation(["full", "full", "partial", "full"]), "recognize")

    def test_boundary_exactly_075_is_recognize(self):
        self.assertEqual(decide_recommendation(["full", "partial"]), "recognize")

    def test_high_average_but_one_uncovered_is_partial(self):
        # 3 full + 1 none = 0.75 average, but one outcome has no coverage at all
        self.assertEqual(decide_recommendation(["full", "full", "full", "none"]), "partial")

    def test_only_partials_is_partial(self):
        # case03 on dev: both outcomes partial = 0.5 average
        self.assertEqual(decide_recommendation(["partial", "partial"]), "partial")

    def test_low_average_is_reject(self):
        # one partial + three none = 0.125 average
        self.assertEqual(decide_recommendation(["partial", "none", "none", "none"]), "reject")

    def test_boundary_exactly_025_is_partial(self):
        self.assertEqual(decide_recommendation(["partial", "none"]), "partial")


if __name__ == "__main__":
    unittest.main()
