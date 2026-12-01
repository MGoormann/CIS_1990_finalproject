"""Feature: F1 (retrieval).

The agent's "find matches" mode: RWTH module -> matching Penn courses (F1 inside the agent).

The credit-transfer agent judges ONE given pair of documents. This mode answers the student's
real question, "which Penn courses could be credited for my RWTH module?", with the same
agent parts:

    plan (F4)  ->  search the Penn catalog for the top K courses (F1, hybrid search)
               ->  extract the RWTH learning outcomes once (frozen prompt)
               ->  judge every candidate with the frozen judge, quote check and rule
               ->  answer: the candidates that reach at least "partial", best first

Ranking of candidates: recognize before partial before reject/not_enough_information; ties
by more points (full = 1, partial = 0.5), then by the better search rank.
If no candidate reaches "partial", the answer is "no match".

    python -m src.find_mode --rwth rwth/Waerme_und_Stoffuebertragung_I.txt
"""

import argparse
import sys
import time
from dataclasses import asdict

from . import pipeline
from .planner import Planner, PlanStep, _finish, _stop, with_retries
from .quotes import quote_in_source
from .trace import record_span

K = 5
METHOD = "hybrid"  # chosen before the first F1 run; not tuned afterwards
ORDER = {"recognize": 0, "partial": 1, "reject": 2, "not_enough_information": 3}


def course_text(searcher, code: str) -> str:
    """All passages of one Penn course, in order (most courses are one passage)."""
    return "\n".join(p["text"] for p in searcher.passages if p["code"] == code)


def find_plan(k: int) -> list[PlanStep]:
    return [
        PlanStep("1", "search", f"Search the Penn catalog for the {k} best matching courses ({METHOD} search)"),
        PlanStep("2", "extract_outcomes", "Extract the RWTH learning outcomes word for word (model call)"),
        PlanStep("3", "judge_candidates", f"Judge each of the {k} candidates with the credit-transfer judge (one model call each)"),
        PlanStep("4", "decide", "Check every quote in code, apply the rule per candidate, rank the candidates"),
    ]


def _points(report: pipeline.Report) -> float:
    return sum(pipeline.POINTS[o.verdict] for o in report.outcomes)


def find_matches_agent(rwth_text: str, searcher, k: int = K, method: str = METHOD) -> dict:
    """Returns the ranked answer plus every candidate's report (for the trace and the analysis)."""
    p = Planner()
    p.steps = find_plan(k)
    p.write_plan("initial plan, written before the first tool call")
    start = time.perf_counter()

    # Step 1: search (retry with longer waits; it only reads the index)
    step = p.step("1")
    try:
        hits = with_retries(p, "load_document", "search the catalog", lambda: searcher.search(rwth_text, method, k))
        step.status = "done"
    except Exception:
        step.status = "failed"
        return _answer(_stop(p, "the list of candidate Penn courses", "the catalog search failed after all tries"), [], [], start, searcher)
    if not hits:
        step.note = "no results"
        return _answer(_stop(p, "the list of candidate Penn courses", "the search found nothing"), [], [], start, searcher)

    # Step 2: extract the outcomes once (same prompt as the credit-transfer agent)
    step = p.step("2")
    try:
        outcomes, call = with_retries(p, "extract_outcomes", "extract outcomes",
                                      lambda: pipeline.extract_outcomes(rwth_text, max_retries=0))
    except Exception:
        step.status = "failed"
        return _answer(_stop(p, "the list of learning outcomes", "the model did not answer after all tries"), hits, [], start, searcher)
    p.calls.append(call)
    step.status = "done"
    if not outcomes:
        return _answer(_stop(p, "the list of learning outcomes", "the RWTH text contains no learning outcomes"), hits, [], start, searcher)
    notes = []
    reworded = sum(not quote_in_source(o, rwth_text) for o in outcomes)
    if reworded:
        notes.append(f"{reworded} of {len(outcomes)} extracted outcomes are not word for word from the RWTH text.")

    # Step 3: judge every candidate (a failed candidate is skipped and named, not fatal)
    step = p.step("3")
    candidates = []
    for h in hits:
        penn = course_text(searcher, h.code)
        try:
            judgments, call = with_retries(
                p, "judge_outcomes", f"judge {h.code}",
                lambda penn=penn: pipeline.judge_outcomes(outcomes, rwth_text, penn, max_retries=0, batch="all", style="compact"))
        except Exception:
            p.event(f"{h.code}: judging failed after all tries; this candidate is left out")
            continue
        p.calls.append(call)
        aligned = pipeline.align_judgments(len(outcomes), judgments)
        report = pipeline.build_report(outcomes, aligned, rwth_text, penn, [call], list(notes))
        candidates.append({"code": h.code, "search_rank": h.rank, "recommendation": report.recommendation,
                           "points": _points(report), "any_invalid_quote": report.any_invalid_quote,
                           "report": asdict(report)})
        record_span("candidate", input=h.code, output=report.recommendation, latency_s=0.0, error=None)
    step.status = "done" if candidates else "failed"
    if not candidates:
        return _answer(_stop(p, "a judged candidate", "every candidate's judgment failed"), hits, [], start, searcher)

    # Step 4: rank
    candidates.sort(key=lambda c: (ORDER[c["recommendation"]], -c["points"], c["search_rank"]))
    p.step("4").status = "done"
    summary = pipeline.Report("see candidates", [], any(c["any_invalid_quote"] for c in candidates), notes)
    return _answer(_finish(p, summary), hits, candidates, start, searcher)


def _answer(report: pipeline.Report, hits, candidates, start, searcher) -> dict:
    matches = [c for c in candidates if c["recommendation"] in ("recognize", "partial")]
    return {"codes": [c["code"] for c in matches][:3],
            "best_recommendation": matches[0]["recommendation"] if matches else "no match",
            "candidates": candidates, "retrieved": [h.code for h in hits],
            "quotes_ok": not report.any_invalid_quote, "missing": report.missing,
            "plan_versions": report.plan_versions, "events": report.events,
            "llm_calls": report.llm_calls, "prompt_tokens": report.prompt_tokens, "output_tokens": report.output_tokens,
            "embed_tokens": getattr(searcher, "last_query_tokens", 0) if METHOD in ("embedding", "hybrid") else 0,
            "model": report.model, "latency_s": round(time.perf_counter() - start, 2)}


def main() -> int:
    from dotenv import load_dotenv

    from .documents import load_document
    from .retrieval import Searcher

    load_dotenv()
    sys.stdout.reconfigure(errors="replace")  # the Windows terminal cannot show every character
    ap = argparse.ArgumentParser(description="Find Penn courses that could be credited for an RWTH module.")
    ap.add_argument("--rwth", required=True, help="an RWTH document in data/documents/, e.g. rwth/X.txt")
    ap.add_argument("--k", type=int, default=K)
    a = ap.parse_args()
    out = find_matches_agent(load_document(a.rwth), Searcher(need_embeddings=True), a.k)
    print(f"Search found: {out['retrieved']}")
    for c in out["candidates"]:
        print(f"  {c['code']:10s} search rank {c['search_rank']}  -> {c['recommendation']:22s} points {c['points']}"
              + ("  (invented quote!)" if c["any_invalid_quote"] else ""))
    print(f"ANSWER: {out['codes'] or 'no match'}  (best: {out['best_recommendation']})")
    if out["missing"]:
        print(f"MISSING: {out['missing']}")
    print(f"{out['llm_calls']} model calls, {out['latency_s']} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
