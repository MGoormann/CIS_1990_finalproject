"""Feature: F3 (multi-agent coordination).

Offline tests for advocate + critic + controller (feature F3).

A fake Gemini plays both agents instantly and for free. We decide what the fake critic
and the fake advocate answer, then check that the controller does the right thing.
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
from src.multiagent import MAX_ROUNDS, CriticItem, CriticReview, Reply, ReplyList, run_multi_agent
from src.pipeline import JudgmentList, OutcomeJudgment, OutcomeList
from src.trace import tracing

PENN, RWTH = "penn/MEAM3330.txt", "rwth/Waerme_und_Stoffuebertragung_I.txt"


class FakeTeam:
    """Advocate claims 'full' for every outcome with a real Penn quote.
    The critic objects to outcome 1 (saying 'partial') in the rounds listed in
    `critic_objects_in`; the advocate answers outcome 1 with `reply`."""

    def __init__(self, critic_objects_in=(), reply="concede"):
        self.critic_objects_in, self.reply = set(critic_objects_in), reply
        self.calls, self.critic_round = [], 0

    def generate_content(self, model, contents, config):
        schema = config.response_schema
        self.calls.append(schema.__name__)
        penn = contents.split("=== PENN COURSE ===\n", 1)[-1]  # the extraction prompt has no Penn text
        quote = penn.strip().splitlines()[0][:30]
        board_nums = [int(n) for n in re.findall(r"^(\d+)\. OUTCOME:", contents, re.M)]
        if schema is OutcomeList:
            rwth = contents.split("=== RWTH MODULE ===\n", 1)[1]
            parsed = OutcomeList(outcomes=[s.strip() for s in re.split(r"(?<=\.)\s+", rwth) if len(s.strip()) > 20][:4])
        elif schema is JudgmentList:
            block = contents.split("OUTCOMES:\n", 1)[1].split("Give exactly one", 1)[0]
            n = sum(bool(re.match(r"^\d+\. ", line)) for line in block.splitlines())
            parsed = JudgmentList(judgments=[OutcomeJudgment(outcome_number=i + 1, verdict="full", rwth_quotes=[],
                                                             penn_quotes=[quote], reasoning="fake") for i in range(n)])
        elif schema is CriticReview:
            self.critic_round += 1
            obj = self.critic_round in self.critic_objects_in
            parsed = CriticReview(reviews=[
                CriticItem(outcome_number=n, decision="object", verdict="partial", objection="only a keyword")
                if (n == 1 and obj) else CriticItem(outcome_number=n, decision="accept", verdict="full", objection="")
                for n in board_nums])
        else:  # ReplyList
            parsed = ReplyList(replies=[Reply(outcome_number=n, response=self.reply,
                                              verdict="partial" if self.reply == "concede" else "full",
                                              penn_quotes=[quote], reasoning="fake reply") for n in board_nums])
        usage = SimpleNamespace(prompt_token_count=100, candidates_token_count=50, thoughts_token_count=0)
        return SimpleNamespace(text=parsed.model_dump_json(), parsed=parsed, usage_metadata=usage)


class MultiAgentTestCase(unittest.TestCase):
    def use(self, team: FakeTeam):
        self.team = team
        llm._client = SimpleNamespace(models=team)

    def setUp(self):
        self._old_client = llm._client
        self._old_sleep, planner.SLEEP = planner.SLEEP, lambda s: None
        self._sleep_patch = mock.patch("src.llm.time.sleep")
        self._sleep_patch.start()

    def tearDown(self):
        llm._client = self._old_client
        planner.SLEEP = self._old_sleep
        self._sleep_patch.stop()

    @staticmethod
    def final(report, n=1):
        return next(b for b in report.board if b["n"] == n)


class HandoffTests(MultiAgentTestCase):
    def test_handoff_is_in_the_trace_and_it_stops_when_critic_accepts(self):
        self.use(FakeTeam())
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.jsonl"
            with tracing(path, "t"):
                report = run_multi_agent(PENN, RWTH)
            spans = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(spans[0]["step"], "plan")  # plan before the first tool call
        handoffs = [(s["input"]["from"], s["input"]["to"]) for s in spans if s["step"] == "handoff"]
        self.assertEqual(handoffs, [("controller", "advocate"), ("advocate", "critic")])
        self.assertIn("board", [s["step"] for s in spans])
        self.assertEqual(report.rounds, 1)  # no objection -> stop after round 1
        self.assertEqual(self.team.calls, ["OutcomeList", "JudgmentList", "CriticReview"])
        self.assertEqual(report.recommendation, "recognize")


class ControllerTests(MultiAgentTestCase):
    def test_advocate_concedes(self):
        self.use(FakeTeam(critic_objects_in={1}, reply="concede"))
        report = run_multi_agent(PENN, RWTH)
        self.assertEqual(report.rounds, 2)
        self.assertEqual(self.final(report)["final_verdict"], "partial")
        self.assertEqual(self.final(report)["decided_by"], "advocate conceded to the critic")
        self.assertEqual(self.final(report, 2)["final_verdict"], "full")
        self.assertNotIn("CriticReview", self.team.calls[3:])  # nothing defended -> no second review

    def test_defence_accepted_by_critic(self):
        self.use(FakeTeam(critic_objects_in={1}, reply="defend"))
        report = run_multi_agent(PENN, RWTH)
        self.assertEqual(self.final(report)["final_verdict"], "full")
        self.assertEqual(self.final(report)["decided_by"], "critic accepted the defence")

    def test_open_objection_at_the_round_limit_critic_has_last_word(self):
        self.use(FakeTeam(critic_objects_in={1, 2}, reply="defend"))
        report = run_multi_agent(PENN, RWTH)
        self.assertEqual(self.final(report)["final_verdict"], "partial")
        self.assertEqual(self.team.calls.count("CriticReview"), MAX_ROUNDS)  # stops at the limit


class AgentFailureTests(MultiAgentTestCase):
    def run_with(self, fault):
        injector = FaultInjector([fault], PENN, RWTH)
        with injecting(injector):
            return run_multi_agent(PENN, RWTH)

    def test_critic_fails_advocate_verdicts_kept_as_not_reviewed(self):
        self.use(FakeTeam(critic_objects_in={1}))
        report = self.run_with(Fault("timeout", "llm:critic", times=0))
        self.assertEqual(report.recommendation, "recognize")
        self.assertTrue(all(b["critic_decision"] == "not reviewed" for b in report.board))
        self.assertTrue(any("not reviewed" in n for n in report.notes))

    def test_advocate_fails_so_it_stops(self):
        self.use(FakeTeam())
        report = self.run_with(Fault("timeout", "llm:advocate", times=0))
        self.assertEqual(report.recommendation, "not_enough_information")
        self.assertIn("advocate", report.missing)

    def test_advocate_reply_fails_objection_stands(self):
        self.use(FakeTeam(critic_objects_in={1}, reply="defend"))
        report = self.run_with(Fault("timeout", "llm:advocate_reply", times=0))
        self.assertEqual(self.final(report)["final_verdict"], "partial")

    def test_short_critic_hiccup_is_retried(self):
        self.use(FakeTeam())
        report = self.run_with(Fault("timeout", "llm:critic", times=1))
        self.assertEqual(self.final(report)["critic_decision"], "accept")


if __name__ == "__main__":
    unittest.main()
