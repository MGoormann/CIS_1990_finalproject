"""Feature: F7 (observability).

Offline tests for tracing (feature F7). No API calls. Run:  python -m unittest discover tests"""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import src.llm as llm
from src.run_eval import FAKE_SYSTEMS, run_one
from src.trace import record_span, redact, tracing
from src.traces import breakdown, filter_spans, load_spans

CASE = {"case_id": "x1", "penn_doc": "penn/MEAM3330.txt", "rwth_doc": "rwth/Waerme_und_Stoffuebertragung_I.txt",
        "expected_recommendation": "reject", "label_type": "constructed"}


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class FakeModels:
    """Stands in for the Gemini client: either answers or raises."""

    def __init__(self, fail: bool):
        self.fail = fail

    def generate_content(self, model, contents, config):
        if self.fail:
            raise ConnectionError("503 UNAVAILABLE")
        usage = SimpleNamespace(prompt_token_count=100, candidates_token_count=20, thoughts_token_count=30)
        return SimpleNamespace(text='{"ok": true}', parsed=None, usage_metadata=usage)


class RedactTests(unittest.TestCase):
    def test_removes_keys_and_emails(self):
        fake_key = "AI" + "za" + "FAKE" + "0" * 30  # built at runtime: no key-shaped text in the repo
        text = f"key {fake_key} and api_key=secret123 mail me@example.com"
        out = redact(text)
        self.assertNotIn("AIzaSy", out)
        self.assertNotIn("secret123", out)
        self.assertNotIn("me@example.com", out)

    def test_works_inside_structures_and_cuts_long_text(self):
        out = redact({"a": ["x@y.de"], "b": "z" * 30_000})
        self.assertEqual(out["a"], ["[REDACTED_EMAIL]"])
        self.assertLess(len(out["b"]), 21_000)


class TracingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "traces.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_trace_active_writes_nothing(self):
        record_span("llm:x", latency_s=1.0)
        self.assertFalse(self.path.exists())

    def test_spans_get_ids_and_metadata(self):
        with tracing(self.path, "t1", case_id="c1", system="agent"):
            record_span("a", latency_s=0.1)
            record_span("b", latency_s=0.2)
        spans = read(self.path)
        self.assertEqual([s["span_id"] for s in spans], [1, 2])
        self.assertTrue(all(s["trace_id"] == "t1" and s["case_id"] == "c1" for s in spans))

    def test_run_one_traces_document_loads_and_result(self):
        run_one(FAKE_SYSTEMS["baseline"], CASE, self.path, "baseline", 0)
        steps = [s["step"] for s in read(self.path)]
        self.assertEqual(steps, ["tool:load_document", "tool:load_document", "result"])

    def test_successful_model_call_is_traced_with_tokens(self):
        old = llm._client
        llm._client = SimpleNamespace(models=FakeModels(fail=False))
        try:
            with tracing(self.path, "t1"):
                llm.call_llm("hello", step="llm:test")
        finally:
            llm._client = old
        span = read(self.path)[0]
        self.assertEqual(span["step"], "llm:test")
        self.assertEqual((span["prompt_tokens"], span["answer_tokens"], span["thinking_tokens"]), (100, 20, 30))
        self.assertEqual(span["input"]["prompt"], "hello")
        self.assertIsNone(span["error"])

    def test_failed_model_call_is_traced_and_still_raises(self):
        old = llm._client
        llm._client = SimpleNamespace(models=FakeModels(fail=True))
        try:
            with tracing(self.path, "t1"):
                with self.assertRaises(RuntimeError):
                    llm.call_llm("hello", step="llm:test", max_retries=1, retry_wait_s=0)
        finally:
            llm._client = old
        span = read(self.path)[0]
        self.assertIn("503", span["error"])
        self.assertEqual(span["attempts"], 2)
        self.assertEqual(len(span["attempt_errors"]), 2)
        self.assertIsNone(span["prompt_tokens"])  # unavailable, documented as null


class SearchAndBreakdownTests(unittest.TestCase):
    SPANS = [
        {"span_id": 1, "step": "llm:judge_outcomes", "case_id": "c1", "system": "agent", "latency_s": 2.0,
         "model": "gemini-3.5-flash-lite", "prompt_tokens": 1000, "output_tokens": 400, "answer_tokens": 100,
         "thinking_tokens": 300, "error": None},
        {"span_id": 2, "step": "tool:load_document", "case_id": "c1", "system": "agent", "latency_s": 0.01,
         "error": None},
        {"span_id": 3, "step": "llm:baseline", "case_id": "c2", "system": "baseline", "latency_s": 1.0,
         "model": "gemini-3.5-flash-lite", "prompt_tokens": 500, "output_tokens": 100, "answer_tokens": 100,
         "thinking_tokens": 0, "error": "boom"},
    ]

    def test_filters(self):
        self.assertEqual(len(filter_spans(self.SPANS, case="c1")), 2)
        self.assertEqual(len(filter_spans(self.SPANS, step="llm")), 2)
        self.assertEqual(len(filter_spans(self.SPANS, errors=True)), 1)
        self.assertEqual(len(filter_spans(self.SPANS, slower_than=1.5)), 1)

    def test_breakdown_by_step(self):
        rows = {r["step"]: r for r in breakdown(self.SPANS, "step")}
        judge = rows["llm:judge_outcomes"]
        self.assertAlmostEqual(judge["cost_usd"], (1000 * 0.30 + 400 * 2.50) / 1e6)
        self.assertEqual(judge["thinking_tokens"], 300)
        self.assertIsNone(rows["tool:load_document"]["cost_usd"])
        self.assertEqual(rows["llm:baseline"]["errors"], 1)

    def test_load_spans_from_run_folder(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "traces.jsonl").write_text(json.dumps(self.SPANS[0]) + "\n", encoding="utf-8")
            self.assertEqual(len(load_spans(Path(d))), 1)


if __name__ == "__main__":
    unittest.main()
