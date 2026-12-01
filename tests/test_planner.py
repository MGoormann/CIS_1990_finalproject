"""Feature: F4 (planning and error recovery).

Offline tests for the planning agent and fault injection (feature F4).

A fake Gemini answers instantly and for free, so every recovery path can be tested
without API calls. Run:  python -m unittest discover tests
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
from src.documents import DOCUMENTS_DIR, _read_document
from src.faults import Fault, FaultInjector, injecting
from src.pipeline import JudgmentList, OutcomeJudgment, OutcomeList
from src.planner import check_document, run_planned_agent
from src.run_eval import SYSTEMS
from src.trace import tracing

PENN, RWTH = "penn/MEAM3330.txt", "rwth/Waerme_und_Stoffuebertragung_I.txt"


class FakeGemini:
    """Answers like Gemini: outcomes = the first sentences of the RWTH text; every outcome
    judged 'full' with a real Penn quote. So without faults the answer is 'recognize'."""

    def __init__(self):
        self.calls = []

    def generate_content(self, model, contents, config):
        schema = config.response_schema
        self.calls.append(schema.__name__)
        if schema is OutcomeList:
            rwth = contents.split("=== RWTH MODULE ===\n", 1)[1]
            sentences = [s.strip() for s in re.split(r"(?<=\.)\s+", rwth) if len(s.strip()) > 20][:4]
            parsed = OutcomeList(outcomes=sentences)
        else:
            block = contents.split("OUTCOMES:\n", 1)[1].split("Give exactly one judgment", 1)[0]
            n = sum(bool(re.match(r"^\d+\. ", line)) for line in block.splitlines())
            quote = contents.split("=== PENN COURSE ===\n", 1)[1].strip().splitlines()[0][:30]
            parsed = JudgmentList(judgments=[
                OutcomeJudgment(outcome_number=i + 1, verdict="full", rwth_quotes=[], penn_quotes=[quote], reasoning="fake")
                for i in range(n)])
        usage = SimpleNamespace(prompt_token_count=100, candidates_token_count=50, thoughts_token_count=0)
        return SimpleNamespace(text=parsed.model_dump_json(), parsed=parsed, usage_metadata=usage)


class PlannerTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGemini()
        self._old_client, llm._client = llm._client, SimpleNamespace(models=self.fake)
        self.waits = []
        self._old_sleep, planner.SLEEP = planner.SLEEP, self.waits.append  # record waits instead of sleeping
        self._sleep_patch = mock.patch("src.llm.time.sleep")  # the simple agent's internal retry wait
        self._sleep_patch.start()

    def tearDown(self):
        llm._client = self._old_client
        planner.SLEEP = self._old_sleep
        self._sleep_patch.stop()

    def run_with(self, *faults, penn=PENN, rwth=RWTH):
        injector = FaultInjector(list(faults), penn, rwth)
        with injecting(injector):
            report = run_planned_agent(penn, rwth)
        return report, injector

    @staticmethod
    def written_versions(report):
        return [v for v in report.plan_versions if v["version"] != "final"]

    @staticmethod
    def final_steps(report):
        return {s["n"]: s["status"] for s in report.plan_versions[-1]["steps"]}


class NoFaultTests(PlannerTestCase):
    def test_plan_is_written_before_the_first_tool_call(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.jsonl"
            with tracing(path, "t"):
                report = run_planned_agent(PENN, RWTH)
            steps = [json.loads(line)["step"] for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(steps[0], "plan")
        self.assertEqual(steps[1], "tool:load_document")
        self.assertEqual(report.recommendation, "recognize")
        self.assertEqual(len(self.written_versions(report)), 1)
        self.assertTrue(all(status == "done" for status in self.final_steps(report).values()))


class ToolFailureTests(PlannerTestCase):
    def test_short_hiccup_is_fixed_by_a_retry(self):
        report, _ = self.run_with(Fault("load_error", "penn", times=1))
        self.assertEqual(report.recommendation, "recognize")
        self.assertEqual(self.waits, [1.0])
        self.assertEqual(len(self.written_versions(report)), 1)  # no replan needed

    def test_waits_get_longer_and_then_it_replans_to_the_backup(self):
        report, _ = self.run_with(Fault("load_error", "rwth", times=0, route="primary"))
        self.assertEqual(self.waits, [1.0, 2.0, 4.0])  # doubling waits before giving up
        self.assertEqual(report.recommendation, "recognize")
        self.assertEqual(len(self.written_versions(report)), 2)
        self.assertEqual(self.final_steps(report)["1"], "failed")
        self.assertEqual(self.final_steps(report)["1b"], "done")

    def test_no_source_works_so_it_stops_and_says_what_is_missing(self):
        report, _ = self.run_with(Fault("load_error", "penn", times=0, route="both"))
        self.assertEqual(report.recommendation, "not_enough_information")
        self.assertIn("Penn course text", report.missing)
        self.assertEqual(self.fake.calls, [])  # it did not ask the model anything


class TimeoutTests(PlannerTestCase):
    def test_big_call_times_out_so_it_splits_into_smaller_calls(self):
        report, _ = self.run_with(Fault("timeout", "llm:judge_outcomes", times=0, only_full_batch=True))
        self.assertEqual(report.recommendation, "recognize")
        steps = self.final_steps(report)
        self.assertEqual((steps["5"], steps["5a"], steps["5b"]), ("failed", "done", "done"))

    def test_every_judge_call_times_out(self):
        report, _ = self.run_with(Fault("timeout", "llm:judge_outcomes", times=0))
        self.assertEqual(report.recommendation, "not_enough_information")

    def test_extraction_always_times_out(self):
        report, _ = self.run_with(Fault("timeout", "llm:extract_outcomes", times=0))
        self.assertEqual(report.recommendation, "not_enough_information")
        self.assertIn("learning outcomes", report.missing)


class BadDataTests(PlannerTestCase):
    def test_empty_text_on_main_source_uses_backup(self):
        report, injector = self.run_with(Fault("bad_data", "penn", mode="empty", route="primary"))
        self.assertEqual(report.recommendation, "recognize")
        self.assertFalse(injector.acted_on_bad_data())

    def test_error_page_is_detected(self):
        report, injector = self.run_with(Fault("bad_data", "rwth", mode="error_page", route="primary"))
        self.assertEqual(report.recommendation, "recognize")
        self.assertFalse(injector.acted_on_bad_data())

    def test_wrong_course_on_both_sources_stops(self):
        report, injector = self.run_with(
            Fault("bad_data", "penn", mode="wrong_course", replacement_doc="penn/STAT4700.txt", route="both"))
        self.assertEqual(report.recommendation, "not_enough_information")
        self.assertFalse(injector.acted_on_bad_data())

    def test_simple_agent_judges_the_broken_page(self):
        injector = FaultInjector([Fault("bad_data", "rwth", mode="error_page", route="primary")], PENN, RWTH)
        with injecting(injector):
            SYSTEMS["agent_noplan"]({"penn_doc": PENN, "rwth_doc": RWTH})
        self.assertTrue(injector.acted_on_bad_data())


class JudgeStyleTests(PlannerTestCase):
    """F7 fix: the final agent asks for short judge answers; agent_before does not."""

    def prompts(self, style):
        seen = []
        real = self.fake.generate_content

        def spy(model, contents, config):
            seen.append(contents)
            return real(model, contents, config)

        self.fake.generate_content = spy
        report = run_planned_agent(PENN, RWTH, judge_style=style)
        return report, [c for c in seen if "OUTCOMES:" in c]

    def test_compact_rule_only_in_the_fixed_agent(self):
        from src.pipeline import COMPACT_RULE
        report, judge_prompts = self.prompts("compact")
        self.assertTrue(all(COMPACT_RULE in c for c in judge_prompts))
        self.assertEqual(report.recommendation, "recognize")
        _, judge_prompts = self.prompts("full")
        self.assertFalse(any(COMPACT_RULE in c for c in judge_prompts))

    def test_final_agent_uses_the_compact_style(self):
        self.assertEqual(planner.JUDGE_STYLE, "compact")  # "lean" was tried on dev and dropped

    def test_lean_style_still_works(self):
        report, judge_prompts = self.prompts("lean")
        self.assertTrue(judge_prompts and all("RWTH quote" not in c and "rwth_quotes" not in c for c in judge_prompts))
        self.assertEqual(report.recommendation, "recognize")
        self.assertFalse(report.any_invalid_quote)  # the outcomes are the RWTH evidence and are real
        self.assertTrue(all(r.rwth_quotes == [r.outcome] for r in report.outcomes))

    def test_lean_reworded_outcome_is_unverified(self):
        from src.pipeline import OutcomeJudgment, build_report
        rwth = "The students can apply the energy balance to technical processes."
        penn = "MEAM 2030 Thermodynamics covers energy balances."
        outcomes = ["The students can apply the energy balance to technical processes.",
                    "Students apply energy balances (reworded)"]
        judgments = [OutcomeJudgment(outcome_number=i + 1, verdict="full", rwth_quotes=[o],
                                     penn_quotes=["energy balances"], reasoning="r") for i, o in enumerate(outcomes)]
        report = build_report(outcomes, judgments, rwth, penn, [], [], outcome_is_rwth_evidence=True)
        self.assertEqual([r.verdict for r in report.outcomes], ["full", "unverified"])
        self.assertFalse(report.any_invalid_quote)


class CheckDocumentTests(unittest.TestCase):
    def test_all_real_documents_pass_the_check(self):
        # no false alarms on the documents we really use
        for side in ("penn", "rwth"):
            for f in sorted((DOCUMENTS_DIR / side).glob("*.txt")):
                rel = f"{side}/{f.name}"
                self.assertEqual(check_document(_read_document(rel), side, rel), [], rel)

    def test_problems_are_named(self):
        self.assertEqual(check_document("", "penn", PENN), ["the text is empty"])
        self.assertTrue(any("cut off" in p for p in check_document("MEAM 3330 short", "penn", PENN)))
        self.assertTrue(any("wrong course" in p for p in check_document(_read_document("penn/STAT4700.txt"), "penn", PENN)))


if __name__ == "__main__":
    unittest.main()
