"""Feature: F7 (observability).

Search and analyze trace files (feature F7, Observability).

    python -m src.traces results/<run>                      # list all spans of a run
    python -m src.traces results/<run> --case case02        # only one case
    python -m src.traces results/<run> --step judge --show  # judge calls, with prompt and answer
    python -m src.traces results/<run> --errors             # only failed steps
    python -m src.traces results/<run> --slower-than 5      # steps that took more than 5 s
    python -m src.traces results/<run> --breakdown          # cost and latency by step type

A path can be a run folder (it then reads traces.jsonl inside it) or a .jsonl file.
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

from .pricing import PRICE_SOURCE, cost_usd
from .stats import percentile


def load_spans(path: Path) -> list[dict]:
    path = Path(path)
    if path.is_dir():
        path = path / "traces.jsonl"
    if not path.is_file():
        raise SystemExit(f"No trace file at {path}")
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def filter_spans(spans: list[dict], case: str | None = None, system: str | None = None,
                 step: str | None = None, errors: bool = False, slower_than: float | None = None) -> list[dict]:
    out = []
    for s in spans:
        if case and s.get("case_id") != case:
            continue
        if system and s.get("system") != system:
            continue
        if step and step not in s.get("step", ""):
            continue
        if errors and not s.get("error"):
            continue
        if slower_than is not None and (s.get("latency_s") or 0) <= slower_than:
            continue
        out.append(s)
    return out


def span_cost(s: dict) -> float | None:
    if s.get("prompt_tokens") is None:
        return None
    return cost_usd(s.get("model"), s.get("prompt_tokens") or 0, s.get("output_tokens") or 0)


def breakdown(spans: list[dict], by: str = "step") -> list[dict]:
    """Group spans (by step type, or by system) and sum latency, tokens and cost."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for s in spans:
        groups[s.get(by) or "?"].append(s)
    total_latency = sum(s.get("latency_s") or 0 for s in spans) or 1
    costs = [span_cost(s) for s in spans]
    total_cost = sum(c for c in costs if c) or None
    rows = []
    for key, items in sorted(groups.items()):
        lat = [s.get("latency_s") or 0 for s in items]
        item_costs = [span_cost(s) for s in items]
        cost = sum(c for c in item_costs if c is not None) if any(c is not None for c in item_costs) else None
        rows.append({
            by: key, "count": len(items), "errors": sum(bool(s.get("error")) for s in items),
            "latency_total_s": sum(lat), "latency_mean_s": sum(lat) / len(lat), "latency_p95_s": percentile(lat, 95),
            "latency_share": sum(lat) / total_latency,
            "prompt_tokens": sum(s.get("prompt_tokens") or 0 for s in items),
            "answer_tokens": sum(s.get("answer_tokens") or 0 for s in items),
            "thinking_tokens": sum(s.get("thinking_tokens") or 0 for s in items),
            "cost_usd": cost, "cost_share": (cost / total_cost) if (cost is not None and total_cost) else None,
        })
    return rows


def format_breakdown(rows: list[dict], by: str = "step") -> str:
    lines = [f"| {by} | count | errors | total s | mean s | p95 s | share of time | tokens in | answer | thinking | cost USD | share of cost |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        cost = "n/a" if r["cost_usd"] is None else f"{r['cost_usd']:.5f}"
        cshare = "n/a" if r["cost_share"] is None else f"{r['cost_share']:.0%}"
        lines.append(
            f"| {r[by]} | {r['count']} | {r['errors']} | {r['latency_total_s']:.1f} | {r['latency_mean_s']:.2f} | "
            f"{r['latency_p95_s']:.2f} | {r['latency_share']:.0%} | {r['prompt_tokens']} | {r['answer_tokens']} | "
            f"{r['thinking_tokens']} | {cost} | {cshare} |")
    lines.append(f"\nPrices: {PRICE_SOURCE}. Tool and check steps have no tokens (n/a).")
    return "\n".join(lines)


def format_span(s: dict, show: bool) -> str:
    tokens = "" if s.get("prompt_tokens") is None else (
        f" tokens in/answer/thinking {s['prompt_tokens']}/{s.get('answer_tokens')}/{s.get('thinking_tokens')}")
    head = (f"{s.get('case_id', '?')} {s.get('system', '?'):8s} #{s['span_id']:<2} {s['step']:22s} "
            f"{s.get('latency_s', 0):7.3f}s{tokens}" + (f"  ERROR: {s['error'][:120]}" if s.get("error") else ""))
    if not show:
        return head
    inp = s.get("input")
    if isinstance(inp, dict):
        inp = inp.get("prompt")
    return head + f"\n    input:  {str(inp)[:600]}\n    output: {str(s.get('output'))[:600]}\n"


def main() -> int:
    p = argparse.ArgumentParser(description="Search and analyze trace files.")
    p.add_argument("path", help="a results/<run> folder or a traces .jsonl file")
    p.add_argument("--case")
    p.add_argument("--system")
    p.add_argument("--step", help="part of the step name, e.g. judge, baseline, tool")
    p.add_argument("--errors", action="store_true")
    p.add_argument("--slower-than", type=float)
    p.add_argument("--show", action="store_true", help="also print input and output")
    p.add_argument("--breakdown", action="store_true", help="cost and latency by step type and by system")
    a = p.parse_args()

    spans = filter_spans(load_spans(Path(a.path)), a.case, a.system, a.step, a.errors, a.slower_than)
    if a.breakdown:
        print(format_breakdown(breakdown(spans, "step"), "step"))
        print()
        print(format_breakdown(breakdown(spans, "system"), "system"))
    else:
        for s in spans:
            print(format_span(s, a.show))
        print(f"\n{len(spans)} spans")
    return 0


if __name__ == "__main__":
    sys.exit(main())
