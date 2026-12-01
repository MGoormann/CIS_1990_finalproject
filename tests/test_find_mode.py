"""Feature: F1 (retrieval).

Offline tests for the agent's find-matches mode (F1 inside the agent).

A fake search returns three made-up Penn courses; a fake Gemini extracts outcomes and judges
each candidate ('full' if the Penn text contains "heat", else 'none').
Run:  python -m unittest discover tests
"""

import json
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import src.llm as llm
import src.planner as planner
from src.faults import Fault, FaultInjector, injecting
from src.find_mode import find_matches_agent
from src.pipeline import JudgmentList, OutcomeJudgment, OutcomeList
from src.retrieval import Hit
from src.trace import tracing

RWTH = ("The students know the mechanisms of heat transfer and can compute conduction. "
        "They can design simple heat exchangers for technical processes.")
COURSES = {
    "MEAM 3330": "MEAM 3330 Heat and Mass Transfer conduction convection radiation heat exchangers design.",
    "CBE 3510": "CBE 3510 Heat and Mass Transport steady-state heat conduction and convective heat transfer.",
    "ECON 0100": "ECON 0100 Introduction to Micro Economics supply demand markets and firms.",
}


class FakeSearcher:
    def __init__(self, codes, fail=False):
        self.codes, self.fail, self.last_query_tokens = codes, fail, 5
        self.passages = [{"code": c, "text": t} for c, t in COURSES.items()]

    def search(self, query, method="hybrid", k=5, *args):
        if self.fail:
            raise ConnectionError("index not reachable")
        return [Hit(i + 1, c, c.replace(" ", "") + "#0", 1.0, COURSES[c], []) for i, c in enumerate(self.codes[:k])]


class FakeGemini:
    def generate_content(self, model, contents, config):
        if config.response_schema is OutcomeList:
            parsed = OutcomeList(outcomes=[s.strip() for s in re.split(r"(?<=\.)\s+", RWTH) if s.strip()])
        else:
            penn = contents.split("=== PENN COURSE ===\n", 1)[1]
            n = len(re.findall(r"^\d+\. ", contents.split("OUTCOMES:\n", 1)[1].split("Give exactly one", 1)[0], re.M))
            covers = "heat" in penn.lower()
            parsed = JudgmentList(judgments=[OutcomeJudgment(
                outcome_number=i + 1, verdict="full" if covers else "none", rwth_quotes=[],
                penn_quotes=[penn.strip()[:25]] if covers else [], reasoning="fake") for i in range(n)])
        usage = SimpleNamespace(prompt_token_count=100, candidates_token_count=50, thoughts_token_count=0)
        return SimpleNamespace(text=parsed.model_dump_json(), parsed=parsed, usage_metadata=usage)


class FindModeTests(unittest.TestCase):
    def setUp(self):
        self._old_client, llm._client = llm._client, SimpleNamespace(models=FakeGemini())
        self._old_sleep, planner.SLEEP = planner.SLEEP, lambda s: None
        self._sleep_patch = mock.patch("src.llm.time.sleep")
        self._sleep_patch.start()

    def tearDown(self):
        llm._client = self._old_client
        planner.SLEEP = self._old_sleep
        self._sleep_patch.stop()

    def test_plan_first_then_every_candidate_is_judged_and_ranked(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.jsonl"
            with tracing(path, "t"):
                out = find_matches_agent(RWTH, FakeSearcher(["ECON 0100", "MEAM 3330", "CBE 3510"]))
            steps = [json.loads(line)["step"] for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(steps[0], "plan")
        self.assertEqual(steps.count("candidate"), 3)
        self.assertEqual(out["codes"], ["MEAM 3330", "CBE 3510"])  # ECON is rejected; ties keep the search order
        self.assertEqual(out["best_recommendation"], "recognize")
        self.assertEqual(out["llm_calls"], 4)  # 1 extraction + 3 judgments
        self.assertTrue(out["quotes_ok"])

    def test_no_candidate_fits(self):
        out = find_matches_agent(RWTH, FakeSearcher(["ECON 0100"]))
        self.assertEqual(out["codes"], [])
        self.assertEqual(out["best_recommendation"], "no match")

    def test_search_fails_so_it_stops_and_says_what_is_missing(self):
        out = find_matches_agent(RWTH, FakeSearcher(["MEAM 3330"], fail=True))
        self.assertEqual(out["codes"], [])
        self.assertIn("candidate Penn courses", out["missing"])
        self.assertTrue(any("try 4 failed" in e for e in out["events"]))  # it retried first

    def test_failed_candidate_is_left_out_not_fatal(self):
        injector = FaultInjector([Fault("timeout", "llm:judge_outcomes", times=4)], "penn/x.txt", "rwth/x.txt")
        with injecting(injector):  # the first candidate's 4 tries all time out
            out = find_matches_agent(RWTH, FakeSearcher(["MEAM 3330", "CBE 3510"]))
        self.assertEqual(out["codes"], ["CBE 3510"])
        self.assertTrue(any("MEAM 3330: judging failed" in e for e in out["events"]))


if __name__ == "__main__":
    unittest.main()
