"""Feature: F1 (retrieval).

Evaluation of feature F1 (handout Section 6.1, Evaluation and Analysis rows).

Part 1 - search quality: for each of the 20 questions (eval/retrieval_questions.json) and
each method (tfidf, bm25, embedding, hybrid): is a right Penn course in the first five
results? (top-5 hit rate, with Wilson 95% intervals; also the rank of the first hit.)

Part 2 - answers: Gemini names the best Penn course for each RWTH module, once WITH the
hybrid search results and once WITHOUT search (from memory). Correct = the first named
course is a right one. We also count named codes that do not exist in the catalog.

Cost and response time are reported for every setup. Boundary queries (no right course
exists) are run too and listed for the analysis, but not scored.

    python -m src.run_retrieval                # parts 1 and 2
    python -m src.run_retrieval --search-only  # part 1 only (word methods are free)
"""

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from .pricing import cost_usd
from .retrieval import EMBED_PRICE_USD_PER_MILLION, METHODS, Searcher
from .stats import paired_bootstrap_diff, paired_counts, percentile, wilson_interval
from .trace import tracing

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = ROOT / "eval" / "retrieval_questions.json"
RESULTS_DIR = ROOT / "results"
SETUPS = ("agent_find", "with_retrieval", "without_retrieval")  # agent_find = the agent's find-matches mode
GERMAN_WORDS = {"und", "der", "die", "das", "von", "mit", "für", "werden", "sowie", "zur"}


def language(text: str) -> str:
    words = text.lower().split()
    return "German" if sum(w in GERMAN_WORDS for w in words) >= max(5, len(words) // 40) else "English"


def expand_gold(gold: list[str], searcher: Searcher) -> set[str]:
    """Right answers plus their cross-listed codes ("Also Offered As")."""
    also = {p["code"]: p["also_offered_as"] for p in searcher.passages}
    out = set(gold)
    for g in gold:
        out.update(also.get(g, []))
    for code, others in also.items():  # a course that lists a gold course as its twin
        if set(others) & set(gold):
            out.add(code)
    return out


def _rate(xs: list[bool]) -> str:
    lo, hi = wilson_interval(sum(xs), len(xs))
    return f"{sum(xs)}/{len(xs)} ({sum(xs) / len(xs):.0%}, 95% Wilson {lo:.0%} to {hi:.0%})"


def run(search_only: bool, out_dir: Path) -> Path:
    data = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    questions, boundary = data["questions"], data["boundary"]
    searcher = Searcher(need_embeddings=True)
    catalog_codes = {p["code"] for p in searcher.passages}
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = out_dir / f"{stamp}_retrieval"
    run_dir.mkdir(parents=True, exist_ok=False)
    trace_path = run_dir / "traces.jsonl"
    (run_dir / "config.json").write_text(json.dumps({
        "kind": "F1 retrieval evaluation", "questions_status": data["status"], "n_questions": len(questions),
        "n_boundary": len(boundary), "methods": METHODS, "k": 5, "answer_setup_with_retrieval": "hybrid, k=5 (chosen before the run)", "answer_setups": SETUPS,
        "agent_find": "plan -> hybrid search top 5 -> extract outcomes once -> frozen compact judge per candidate -> rank",
        "embed_price_usd_per_million": EMBED_PRICE_USD_PER_MILLION}, indent=2), encoding="utf-8")

    records = []
    # ---- part 1: search quality
    for q in questions + boundary:
        gold = expand_gold(q["gold_codes"], searcher)
        for method in METHODS:
            with tracing(trace_path, f"{q['qid']}:search:{method}", case_id=q["qid"], system=f"search:{method}"):
                start = time.perf_counter()
                hits = searcher.search(q["query"], method, 5)
                latency = time.perf_counter() - start
            codes = [h.code for h in hits]
            first = next((h.rank for h in hits if h.code in gold), None)
            embed_tokens = searcher.last_query_tokens if method in ("embedding", "hybrid") else 0
            records.append({"part": "search", "qid": q["qid"], "module": q["rwth_module"], "language": language(q["query"]),
                            "boundary": not q["gold_codes"], "method": method, "top5": codes, "gold": sorted(gold),
                            "hit": first is not None, "first_hit_rank": first, "latency_s": round(latency, 3),
                            "embed_tokens": embed_tokens, "cost_usd": embed_tokens / 1e6 * EMBED_PRICE_USD_PER_MILLION})
            print(f"{q['qid']} {method:9s} {'HIT ' + str(first) if first else ('-' if q['gold_codes'] else 'boundary')}  {codes}")

    # ---- part 2: answers with and without retrieval, and the agent's find-matches mode
    if not search_only:
        from .find_mode import find_matches_agent
        from .rag import find_matches

        def answer(setup: str, query: str) -> dict:
            if setup == "agent_find":
                out = find_matches_agent(query, searcher)
                return {**out, "quotes_ok": [out["quotes_ok"]],
                        "reasoning": f"best: {out['best_recommendation']}; candidates: "
                                     + ", ".join(f"{c['code']}={c['recommendation']}" for c in out["candidates"])}
            return find_matches(query, use_retrieval=setup == "with_retrieval", searcher=searcher)

        for q in questions + boundary:
            gold = expand_gold(q["gold_codes"], searcher)
            for setup in SETUPS:
                with tracing(trace_path, f"{q['qid']}:answer:{setup}", case_id=q["qid"], system=f"answer:{setup}"):
                    try:
                        out, err = answer(setup, q["query"]), None
                    except Exception as e:  # recorded, not crashing the run
                        out, err = {"codes": [], "quotes_ok": [], "latency_s": 0, "prompt_tokens": 0, "output_tokens": 0,
                                    "embed_tokens": 0, "model": None, "retrieved": [], "reasoning": ""}, f"{type(e).__name__}: {e}"
                codes = out["codes"]
                cost = (cost_usd(out["model"], out["prompt_tokens"], out["output_tokens"]) or 0.0) + \
                    out["embed_tokens"] / 1e6 * EMBED_PRICE_USD_PER_MILLION
                rec = {"part": "answer", "qid": q["qid"], "module": q["rwth_module"], "language": language(q["query"]),
                       "boundary": not q["gold_codes"], "setup": setup, "codes": codes, "gold": sorted(gold),
                       "correct": bool(codes) and codes[0] in gold, "any_correct": any(c in gold for c in codes),
                       "said_none": not codes, "invented_codes": [c for c in codes if c not in catalog_codes],
                       "quotes_ok": all(out["quotes_ok"]), "retrieved": out["retrieved"], "reasoning": out["reasoning"],
                       "latency_s": out["latency_s"], "prompt_tokens": out["prompt_tokens"], "output_tokens": out["output_tokens"],
                       "embed_tokens": out["embed_tokens"], "cost_usd": cost, "error": err,
                       "llm_calls": out.get("llm_calls", 1), "candidates": [
                           {k: c[k] for k in ("code", "search_rank", "recommendation", "points", "any_invalid_quote")}
                           for c in out.get("candidates", [])]}
                records.append(rec)
                mark = "boundary" if rec["boundary"] else ("RIGHT" if rec["correct"] else "wrong")
                print(f"{q['qid']} {setup:17s} {mark:8s} {codes} invented={rec['invented_codes']}")

    with open(run_dir / "results.jsonl", "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    text = summarize(records, data["status"], run_dir.name)
    (run_dir / "summary.md").write_text(text, encoding="utf-8")
    print("\n" + text + f"\nSaved to {run_dir}")
    return run_dir


def summarize(records: list[dict], status: str, run_id: str) -> str:
    lines = [f"# Run {run_id}", "", f"Questions: {status}", "", "## Part 1: is a right course in the top 5?", "",
             "| method | top-5 hit rate | German queries | English queries | mean rank of first hit | mean latency s | p95 s | cost per query |",
             "|---|---|---|---|---|---|---|---|"]
    scored = [r for r in records if r["part"] == "search" and not r["boundary"]]
    hits_by = {}
    for m in METHODS:
        rs = [r for r in scored if r["method"] == m]
        hits_by[m] = [r["hit"] for r in rs]
        de = [r["hit"] for r in rs if r["language"] == "German"]
        en = [r["hit"] for r in rs if r["language"] == "English"]
        ranks = [r["first_hit_rank"] for r in rs if r["hit"]]
        lat = [r["latency_s"] for r in rs]
        lines.append(f"| {m} | {_rate(hits_by[m])} | {sum(de)}/{len(de)} | {sum(en)}/{len(en)} | "
                     f"{sum(ranks) / len(ranks) if ranks else float('nan'):.1f} | {sum(lat) / len(lat):.2f} | "
                     f"{percentile(lat, 95):.2f} | ${sum(r['cost_usd'] for r in rs) / len(rs):.6f} |")
    lines.append("")
    for a, b in (("embedding", "bm25"), ("hybrid", "bm25"), ("hybrid", "embedding"), ("bm25", "tfidf")):
        pc = paired_counts(hits_by[a], hits_by[b])
        d, lo, hi = paired_bootstrap_diff(hits_by[a], hits_by[b])
        verdict = "inconclusive (the interval includes 0)" if lo <= 0 <= hi else (f"{a} better" if d > 0 else f"{b} better")
        lines.append(f"- {a} vs {b}: {a} only {pc['agent_only_pass']}, {b} only {pc['baseline_only_pass']}; "
                     f"difference {d:+.0%}, 95% paired bootstrap {lo:+.0%} to {hi:+.0%} -> {verdict}")

    answers = [r for r in records if r["part"] == "answer"]
    if answers:
        lines += ["", "## Part 2: is the first named course a right one?", "",
                  "| setup | correct | any of the 3 right | said 'none' | invented codes | quotes real | errors | mean latency s | p95 s | cost per question |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        res = {}
        for setup in [s for s in SETUPS if any(r["setup"] == s for r in answers)]:
            rs = [r for r in answers if r["setup"] == setup and not r["boundary"]]
            res[setup] = [r["correct"] for r in rs]
            lat = [r["latency_s"] for r in rs]
            lines.append(f"| {setup} | {_rate(res[setup])} | {sum(r['any_correct'] for r in rs)}/{len(rs)} | "
                         f"{sum(r['said_none'] for r in rs)} | {sum(len(r['invented_codes']) for r in rs)} | "
                         f"{sum(r['quotes_ok'] for r in rs)}/{len(rs)} | {sum(r['error'] is not None for r in rs)} | "
                         f"{sum(lat) / len(lat):.1f} | {percentile(lat, 95):.1f} | ${sum(r['cost_usd'] for r in rs) / len(rs):.5f} |")
        lines.append("")
        for a, b in (("agent_find", "with_retrieval"), ("agent_find", "without_retrieval"), ("with_retrieval", "without_retrieval")):
            if a not in res or b not in res:
                continue
            pc = paired_counts(res[a], res[b])
            d, lo, hi = paired_bootstrap_diff(res[a], res[b])
            verdict = "inconclusive (the interval includes 0)" if lo <= 0 <= hi else (f"{a} better" if d > 0 else f"{b} better")
            lines.append(f"- {a} vs {b}: {a} only {pc['agent_only_pass']}, {b} only {pc['baseline_only_pass']}, "
                         f"both {pc['both_pass']}, neither {pc['both_fail']}; difference {d:+.0%}, "
                         f"95% paired bootstrap {lo:+.0%} to {hi:+.0%} -> {verdict}")
        lines += ["", "Boundary queries (no right course exists):"]
        for r in [r for r in answers if r["boundary"]]:
            lines.append(f"- {r['qid']} {r['module']} / {r['setup']}: {r['codes'] or 'none'}")
    return "\n".join(lines) + "\n"


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv()
    sys.stdout.reconfigure(errors="replace")  # the Windows terminal cannot show every character
    ap = argparse.ArgumentParser(description="Evaluate F1 retrieval.")
    ap.add_argument("--search-only", action="store_true")
    ap.add_argument("--out", default=str(RESULTS_DIR))
    a = ap.parse_args()
    run(a.search_only, Path(a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
