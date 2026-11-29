"""Run the agent on one case:  python run_case.py <case-id>

Runs the final (planning) agent, prints its report and plan, and writes a trace of every
step to results/run_case/ (features F4 and F7).
"""

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from src.documents import load_case
from src.pipeline import format_report
from src.multiagent import run_multi_agent
from src.planner import run_planned_agent
from src.trace import tracing

TRACE_DIR = Path(__file__).resolve().parent / "results" / "run_case"


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the credit-transfer agent on one case.")
    parser.add_argument("case_id", help="a case_id from eval/cases.csv, for example case01")
    parser.add_argument("--multi", action="store_true", help="use advocate + critic + controller (F3)")
    args = parser.parse_args()
    system = "multiagent" if args.multi else "agent"
    run = run_multi_agent if args.multi else run_planned_agent

    case = load_case(args.case_id)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    trace_path = TRACE_DIR / f"{stamp}_{args.case_id}.jsonl"
    with tracing(trace_path, f"{args.case_id}:{system}:run_case", case_id=args.case_id, system=system, repeat=0):
        report = run(case["penn_doc"], case["rwth_doc"])

    print(format_report(report))
    print()
    print(f"Expected: {case['expected_recommendation']}   Got: {report.recommendation}")
    recommendation_ok = report.recommendation == case["expected_recommendation"]
    quotes_ok = not report.any_invalid_quote
    print(f"Recommendation matches: {recommendation_ok}   All quotes real: {quotes_ok}")
    print(f"Trace: {trace_path.relative_to(Path(__file__).resolve().parent)}")
    print(f"       (inspect it with: python -m src.traces {trace_path.relative_to(Path(__file__).resolve().parent)} --show)")
    return 0 if recommendation_ok and quotes_ok else 1


if __name__ == "__main__":
    sys.exit(main())
