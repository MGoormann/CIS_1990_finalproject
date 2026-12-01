"""Feature: core.

Offline tests for the evaluation runner (no API calls). Run:  python -m unittest discover tests"""

import unittest

from src.run_eval import FAKE_SYSTEMS, run_one, summarize

CASE = {"case_id": "x1", "penn_doc": "penn/MEAM3330.txt", "rwth_doc": "rwth/Waerme_und_Stoffuebertragung_I.txt",
        "expected_recommendation": "reject", "label_type": "constructed"}


class RunOneTests(unittest.TestCase):
    def test_pass_is_graded_in_code(self):
        rec = run_one(FAKE_SYSTEMS["baseline"], CASE)  # the fake baseline always says "reject"
        self.assertTrue(rec["passed"])
        self.assertIsNone(rec["error"])

    def test_missing_document_is_recorded_not_crashing(self):
        rec = run_one(FAKE_SYSTEMS["baseline"], {**CASE, "penn_doc": "penn/DOES_NOT_EXIST.txt"})
        self.assertFalse(rec["passed"])
        self.assertIn("FileNotFoundError", rec["error"])

    def test_system_crash_is_recorded(self):
        def broken(case):
            raise RuntimeError("Gemini call failed after 2 attempts: 503 UNAVAILABLE")
        rec = run_one(broken, CASE)
        self.assertFalse(rec["passed"])
        self.assertIn("503", rec["error"])

    def test_invented_quote_fails_even_with_right_answer(self):
        def liar(case):
            return {"recommendation": "reject", "any_invalid_quote": True, "model": "m", "llm_calls": 1,
                    "prompt_tokens": 1, "output_tokens": 1, "details": {}}
        rec = run_one(liar, CASE)
        self.assertTrue(rec["recommendation_ok"])
        self.assertFalse(rec["passed"])


class SummarizeTests(unittest.TestCase):
    def test_paired_summary(self):
        def rec(cid, system, passed):
            return {"case_id": cid, "system": system, "repeat": 0, "passed": passed, "recommendation_ok": passed,
                    "quotes_ok": True, "error": None, "latency_s": 1.0, "llm_calls": 1, "prompt_tokens": 10,
                    "output_tokens": 5, "model": "m", "label_type": "real", "recommendation": "reject"}
        records = [rec("a", "agent", True), rec("a", "baseline", False),
                   rec("b", "agent", True), rec("b", "baseline", True)]
        s = summarize(records, ["agent", "baseline"], repeats=1)
        self.assertEqual(s["systems"]["agent"]["passes"], 2)
        self.assertEqual(s["paired"]["agent_only_pass"], 1)
        self.assertEqual(s["paired"]["both_pass"], 1)
        self.assertAlmostEqual(s["paired"]["diff_agent_minus_baseline"], 0.5)

    def test_several_pairs(self):
        def rec(cid, system, passed):
            return {"case_id": cid, "system": system, "repeat": 0, "passed": passed, "recommendation_ok": passed,
                    "quotes_ok": True, "error": None, "latency_s": 1.0, "llm_calls": 1, "prompt_tokens": 10,
                    "output_tokens": 5, "model": "m", "label_type": "real", "recommendation": "reject"}
        records = [rec("a", "agent", True), rec("a", "baseline", False), rec("a", "multiagent", False)]
        s = summarize(records, ["agent", "baseline", "multiagent"], 1, [("agent", "baseline"), ("multiagent", "agent")])
        self.assertEqual([(p["first"], p["second"]) for p in s["pairs"]], [("agent", "baseline"), ("multiagent", "agent")])
        self.assertEqual(s["pairs"][1]["second_only_pass"], 1)
        self.assertIs(s["paired"], s["pairs"][0])


if __name__ == "__main__":
    unittest.main()
