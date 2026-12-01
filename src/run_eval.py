"""Feature: core.

The evaluation runner (handout, Section 4: Evaluation row, and Section 4.2).

It runs the agent and the baseline on the same cases, grades every answer in code,
saves the per-case evidence, and computes the statistics.

    python -m src.run_eval                      # all dev cases, agent + baseline
    python -m src.run_eval --cases case01       # only some cases
    python -m src.run_eval --split test --confirm-test   # the final, held-out run
    python -m src.run_eval --cases case01,case02,case03,case04,case05 --repeats 3 --label repeats
    python -m src.run_eval --fake               # offline dry run with fake systems, no API calls

Grading rule (proposal, Section 3): a case passes only if the recommendation matches the
expected one AND every quote in the answer really appears in its source document.
The systems only ever see the two documents, never the expected answer.
"""

import argparse
import json
import platform
import subprocess
import sys
import time
from dataclasses import asdict
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from statistics import mean

from .cases import load_cases
from .documents import load_document
from .pricing import PRICE_SOURCE, cost_usd
from .stats import paired_bootstrap_diff, paired_counts, percentile, wilson_interval
from .trace import record_span, tracing

ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = ROOT / "results"
BOOTSTRAP_RESAMPLES = 10_000
BOOTSTRAP_SEED = 0



# ---------- the systems ----------------------------------------------------------------

# Each system gets only the case's two document paths (never the expected answer) and
# loads the documents itself, because loading is one of the agent's tool steps.

def _as_record(report) -> dict:
    return {"recommendation": report.recommendation, "any_invalid_quote": report.any_invalid_quote,
            "model": report.model, "llm_calls": report.llm_calls, "prompt_tokens": report.prompt_tokens,
            "output_tokens": report.output_tokens, "details": asdict(report)}


def _agent(case: dict) -> dict:
    """The final agent: plans first, retries, replans (F4)."""
    from .planner import run_planned_agent

    return _as_record(run_planned_agent(case["penn_doc"], case["rwth_doc"]))


def _agent_before(case: dict) -> dict:
    """The final agent BEFORE the F7 fix (long judge answers), for the F7 before/after comparison."""
    from .planner import run_planned_agent

    return _as_record(run_planned_agent(case["penn_doc"], case["rwth_doc"], judge_style="full"))


def _agent_noplan(case: dict) -> dict:
    """The simple tool-calling agent without a plan (comparison for F4): loads once, one retry per model call."""
    from .pipeline import run_pipeline

    return _as_record(run_pipeline(load_document(case["penn_doc"]), load_document(case["rwth_doc"])))


def _multiagent(case: dict) -> dict:
    """Advocate + critic + controller (F3), with the planning agent's loading and checks."""
    from .multiagent import run_multi_agent

    return _as_record(run_multi_agent(case["penn_doc"], case["rwth_doc"]))


def _baseline(case: dict) -> dict:
    from .baseline import run_baseline

    return _as_record(run_baseline(load_document(case["penn_doc"]), load_document(case["rwth_doc"])))


def _fake_agent(case: dict) -> dict:
    """Offline stand-in to test the runner: right on constructed cases, 'partial' on real ones."""
    load_document(case["penn_doc"]), load_document(case["rwth_doc"])
    rec = case["expected_recommendation"] if case["label_type"] == "constructed" else "partial"
    return {"recommendation": rec, "any_invalid_quote": False, "model": "fake", "llm_calls": 0,
            "prompt_tokens": 0, "output_tokens": 0, "details": {}}


def _fake_baseline(case: dict) -> dict:
    load_document(case["penn_doc"]), load_document(case["rwth_doc"])
    return {"recommendation": "reject", "any_invalid_quote": False, "model": "fake", "llm_calls": 0,
            "prompt_tokens": 0, "output_tokens": 0, "details": {}}


SYSTEMS = {"agent": _agent, "agent_before": _agent_before, "agent_noplan": _agent_noplan,
           "multiagent": _multiagent, "baseline": _baseline}
FAKE_SYSTEMS = {"agent": _fake_agent, "agent_before": _fake_agent, "agent_noplan": _fake_agent,
                "multiagent": _fake_agent, "baseline": _fake_baseline}


# ---------- running --------------------------------------------------------------------

def _git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return "unavailable"


def run_one(system_fn, case: dict, trace_path: Path | None = None, system: str = "", repeat: int = 0) -> dict:
    """Run one system on one case. Any failure is recorded instead of crashing the run.

    If `trace_path` is given, every step is written there as a span (feature F7)."""
    trace_id = f"{case['case_id']}:{system}:r{repeat}"
    record = {"recommendation": None, "any_invalid_quote": None, "model": None, "llm_calls": None,
              "prompt_tokens": None, "output_tokens": None, "details": {}, "error": None,
              "trace_id": trace_id if trace_path else None}
    if trace_path is None:
        _run_into(record, system_fn, case)
    else:
        with tracing(trace_path, trace_id, case_id=case["case_id"], system=system, repeat=repeat):
            _run_into(record, system_fn, case)
            record_span("result", input=None, output=record["recommendation"],
                        latency_s=record["latency_s"], error=record["error"])
    record["recommendation_ok"] = record["recommendation"] == case["expected_recommendation"]
    record["quotes_ok"] = record["error"] is None and record["any_invalid_quote"] is False
    record["passed"] = record["recommendation_ok"] and record["quotes_ok"]
    return record


def _run_into(record: dict, system_fn, case: dict) -> None:
    start = time.perf_counter()
    try:
        record.update(system_fn(case))
    except Exception as error:
        record["error"] = f"{type(error).__name__}: {str(error)[:500]}"
    record["latency_s"] = round(time.perf_counter() - start, 3)  # includes retries and waits


def run(split: str, systems: list[str], case_ids: list[str] | None, repeats: int, label: str,
        out_dir: Path, fake: bool, pairs: list[tuple[str, str]] | None = None) -> Path:
    cases = load_cases(split)
    if case_ids:
        missing = set(case_ids) - {c["case_id"] for c in cases}
        if missing:
            raise SystemExit(f"Not in the {split} split: {sorted(missing)}")
        cases = [c for c in cases if c["case_id"] in case_ids]
    table = FAKE_SYSTEMS if fake else SYSTEMS

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}_{split}_{label}" + ("_fake" if fake else "")
    run_dir = out_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=False)

    from .llm import DEFAULT_MODEL, REQUEST_TIMEOUT_MS
    import os

    config = {
        "run_id": run_id, "started_utc": stamp, "split": split, "label": label, "fake": fake,
        "systems": systems, "pairs": pairs or systems[:2], "repeats": repeats, "case_ids": [c["case_id"] for c in cases],
        "git_commit": _git("rev-parse", "HEAD"), "git_uncommitted_changes": bool(_git("status", "--porcelain")),
        "model": os.environ.get("GEMINI_MODEL", DEFAULT_MODEL), "temperature": 0.0,
        "retry_policy": "1 retry per model call after 5 s; 90 s timeout per request",
        "request_timeout_ms": REQUEST_TIMEOUT_MS, "latency_includes": "document loading, all model calls, retries and waits",
        "python": platform.python_version(), "google_genai": version("google-genai"),
        "bootstrap": {"resamples": BOOTSTRAP_RESAMPLES, "seed": BOOTSTRAP_SEED},
    }
    (run_dir / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")

    records = []
    with open(run_dir / "results.jsonl", "w", encoding="utf-8") as f:
        for case in cases:
            for r in range(repeats):
                for name in systems:
                    rec = {"run_id": run_id, "case_id": case["case_id"], "split": split, "system": name,
                           "repeat": r, "expected": case["expected_recommendation"],
                           "label_type": case["label_type"],
                           **run_one(table[name], case, run_dir / "traces.jsonl", name, r)}
                    records.append(rec)
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    f.flush()  # keep what is done even if the run stops halfway
                    status = "PASS" if rec["passed"] else ("ERROR" if rec["error"] else "fail")
                    print(f"{case['case_id']} r{r} {name:8s} -> {rec['recommendation']!s:24s} {status}  {rec['latency_s']:.1f}s")

    summary = summarize(records, systems, repeats, pairs)
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (run_dir / "summary.md").write_text(format_summary(summary, config), encoding="utf-8")
    print()
    print(format_summary(summary, config))
    print(f"Saved to {run_dir}")
    return run_dir


# ---------- summarizing ----------------------------------------------------------------

def _cost(model: str, prompt_tokens: float, output_tokens: float) -> float | None:
    return cost_usd(model, prompt_tokens, output_tokens)


def _pair(primary: list[dict], first: str, second: str) -> dict:
    """Paired comparison of two systems on the cases both ran (handout Section 4.2, step 3)."""
    by_case = {}
    for r in primary:
        by_case.setdefault(r["case_id"], {})[r["system"]] = r["passed"]
    ids = sorted(c for c, v in by_case.items() if first in v and second in v)
    a = [by_case[c][first] for c in ids]
    b = [by_case[c][second] for c in ids]
    obs, lo, hi = paired_bootstrap_diff(a, b, BOOTSTRAP_RESAMPLES, BOOTSTRAP_SEED)
    verdict = "inconclusive (the interval includes 0)" if lo <= 0 <= hi else (
        f"{first} better on this sample" if obs > 0 else f"{second} better on this sample")
    counts = paired_counts(a, b)  # keys say "agent"/"baseline" = first/second system
    return {"n": len(ids), "first": first, "second": second, **counts,
            "first_only_pass": counts["agent_only_pass"], "second_only_pass": counts["baseline_only_pass"],
            "diff_first_minus_second": obs, "diff_agent_minus_baseline": obs,
            "bootstrap_95": [lo, hi], "verdict": verdict}


def summarize(records: list[dict], systems: list[str], repeats: int,
              pairs: list[tuple[str, str]] | None = None) -> dict:
    primary = [r for r in records if r["repeat"] == 0]
    out: dict = {"systems": {}, "repeats": repeats}
    for name in systems:
        rows = [r for r in primary if r["system"] == name]
        n, k = len(rows), sum(r["passed"] for r in rows)
        lat = [r["latency_s"] for r in rows]
        ok_rows = [r for r in rows if r["error"] is None]
        p_tok = mean(r["prompt_tokens"] for r in ok_rows) if ok_rows else 0
        o_tok = mean(r["output_tokens"] for r in ok_rows) if ok_rows else 0
        model = ok_rows[0]["model"] if ok_rows else ""
        cost = _cost(model, p_tok, o_tok)
        by_type = {}
        for t in sorted({r["label_type"] for r in rows}):
            sub = [r for r in rows if r["label_type"] == t]
            if sub:
                kt = sum(r["passed"] for r in sub)
                by_type[t] = {"n": len(sub), "passes": kt, "wilson_95": wilson_interval(kt, len(sub))}
        out["systems"][name] = {
            "n": n, "passes": k, "pass_rate": k / n if n else None, "wilson_95": wilson_interval(k, n),
            "recommendation_ok": sum(r["recommendation_ok"] for r in rows),
            "quotes_ok": sum(r["quotes_ok"] for r in rows),
            "errors": sum(r["error"] is not None for r in rows),
            "by_label_type": by_type,
            "latency_mean_s": mean(lat) if lat else None, "latency_p95_s": percentile(lat, 95) if lat else None,
            "mean_llm_calls": mean(r["llm_calls"] for r in ok_rows) if ok_rows else None,
            "mean_prompt_tokens": p_tok, "mean_output_tokens": o_tok,
            "model": model, "est_cost_per_task_usd": cost,
        }
    pairs = pairs or ([(systems[0], systems[1])] if len(systems) >= 2 else [])
    out["pairs"] = [_pair(primary, a, b) for a, b in pairs]
    if out["pairs"]:
        out["paired"] = out["pairs"][0]  # the first pair (agent vs baseline), as before
    if repeats > 1:
        var = {}
        for name in systems:
            for cid in sorted({r["case_id"] for r in records}):
                runs = [r for r in records if r["system"] == name and r["case_id"] == cid]
                recs = [r["recommendation"] for r in runs]
                lats = [r["latency_s"] for r in runs]
                var.setdefault(name, []).append({"case_id": cid, "recommendations": recs,
                                                 "all_same": len(set(recs)) == 1,
                                                 "latency_min_s": min(lats), "latency_max_s": max(lats)})
        out["repeat_variability"] = var
    return out


def _pct(x) -> str:
    return "n/a" if x is None or x != x else f"{x:.0%}"


def format_summary(s: dict, config: dict) -> str:
    lines = [f"# Run {config['run_id']}", "",
             f"split: {config['split']} | model: {config['model']} | temperature 0 | commit {config['git_commit'][:7]}"
             + (" (uncommitted changes!)" if config["git_uncommitted_changes"] else ""), ""]
    lines.append("| system | passes | pass rate | 95% Wilson | rec. ok | quotes ok | errors | mean s | p95 s | calls | tokens in/out |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for name, v in s["systems"].items():
        lo, hi = v["wilson_95"]
        lines.append(
            f"| {name} | {v['passes']}/{v['n']} | {_pct(v['pass_rate'])} | {_pct(lo)} to {_pct(hi)} | "
            f"{v['recommendation_ok']} | {v['quotes_ok']} | {v['errors']} | {v['latency_mean_s'] or 0:.1f} | "
            f"{v['latency_p95_s'] or 0:.1f} | {v['mean_llm_calls'] if v['mean_llm_calls'] is not None else 'n/a'} | "
            f"{v['mean_prompt_tokens']:.0f}/{v['mean_output_tokens']:.0f} |")
    lines.append("")
    for name, v in s["systems"].items():
        parts = [f"{t}: {d['passes']}/{d['n']}" for t, d in v["by_label_type"].items()]
        cost = v["est_cost_per_task_usd"]
        lines.append(f"- {name}: by label type {', '.join(parts)}; est. cost per task: "
                     + (f"${cost:.5f} ({PRICE_SOURCE})" if cost is not None else "unavailable (no price entered)"))
    for p in s.get("pairs") or ([s["paired"]] if "paired" in s else []):
        lo, hi = p["bootstrap_95"]
        lines += ["", f"Paired {p['first']} vs {p['second']} ({p['n']} cases): both pass {p['both_pass']}, "
                      f"{p['first']} only {p['first_only_pass']}, {p['second']} only {p['second_only_pass']}, "
                      f"both fail {p['both_fail']}",
                  f"Difference {p['first']} - {p['second']}: {p['diff_first_minus_second']:+.0%}, "
                  f"95% paired bootstrap {lo:+.0%} to {hi:+.0%} -> {p['verdict']}"]
    if "repeat_variability" in s:
        lines += ["", "Repeat variability:"]
        for name, rows in s["repeat_variability"].items():
            same = sum(r["all_same"] for r in rows)
            lines.append(f"- {name}: same answer in all repeats on {same}/{len(rows)} cases")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the evaluation (agent vs baseline).")
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    parser.add_argument("--systems", default="agent,baseline")
    parser.add_argument("--cases", default="", help="comma-separated case ids (default: all in the split)")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--label", default="", help="a name for this run, e.g. primary or repeats")
    parser.add_argument("--out", default=str(RESULTS_DIR))
    parser.add_argument("--fake", action="store_true", help="offline fake systems, no API calls")
    parser.add_argument("--pairs", default="", help="paired comparisons, e.g. agent:baseline,multiagent:agent "
                                                    "(default: the first two systems)")
    parser.add_argument("--confirm-test", action="store_true", help="required to run the held-out test split")
    args = parser.parse_args()

    if args.split == "test" and not args.confirm_test and not args.fake:
        print("The test split is the held-out set (handout, Section 4.2). Run it only after the design "
              "is frozen, and add --confirm-test to do so.")
        return 2
    systems = [s.strip() for s in args.systems.split(",") if s.strip()]
    unknown = set(systems) - set(SYSTEMS)
    if unknown:
        print(f"Unknown systems: {sorted(unknown)}; choose from {sorted(SYSTEMS)}")
        return 2
    case_ids = [c.strip() for c in args.cases.split(",") if c.strip()] or None
    pairs = [tuple(x.split(":")) for x in args.pairs.split(",") if x.strip()] or None
    if pairs and any(len(pr) != 2 or not set(pr) <= set(systems) for pr in pairs):
        print(f"Each pair must be two of the chosen systems {systems}, written a:b")
        return 2
    label = args.label or ("repeats" if args.repeats > 1 else "primary")
    run(args.split, systems, case_ids, args.repeats, label, Path(args.out), args.fake, pairs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
