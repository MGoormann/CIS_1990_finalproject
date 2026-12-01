"""Feature: F4 (planning and error recovery).

Fault runner for feature F4 (handout Section 6.4, Evaluation part).

Runs the planning agent and the simple agent without a plan on the same 15 fault cases
(eval/fault_cases.json) and saves per-case results, traces and a summary, using the same
grading and statistics as the main runner.

    python -m src.run_faults                     # all 15 fault cases, agent vs agent_noplan
    python -m src.run_faults --cases F01,T03     # only some
    python -m src.run_faults --repeats 3 --cases F01,F04,T02,B02,B04 --label repeats
    python -m src.run_faults --fake              # offline dry run (fake systems, no API calls)

A fault case passes only if the final answer is the expected one, all quotes are real,
nothing crashed, AND the system did not judge a broken document (answering from broken
data counts as a failure even when the label happens to match).
"""

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .cases import load_cases
from .faults import Fault, FaultInjector, injecting
from .run_eval import FAKE_SYSTEMS, SYSTEMS, _git, format_summary, run_one, summarize

ROOT = Path(__file__).resolve().parent.parent
FAULTS_FILE = ROOT / "eval" / "fault_cases.json"
RESULTS_DIR = ROOT / "results"
FAULT_TYPES = ("tool_failure", "timeout", "bad_data")


def load_fault_cases(path: Path = FAULTS_FILE) -> list[dict]:
    cases = json.loads(path.read_text(encoding="utf-8"))["cases"]
    dev_ids = {c["case_id"] for c in load_cases("dev")}
    problems = [f"{c['fault_id']}: base case {c['base_case']} is not a dev case" for c in cases if c["base_case"] not in dev_ids]
    if problems:
        raise SystemExit("\n".join(problems))
    return cases


def run_faults(systems: list[str], ids: list[str] | None, repeats: int, label: str, out_dir: Path, fake: bool) -> Path:
    fault_cases = [c for c in load_fault_cases() if not ids or c["fault_id"] in ids]
    base = {c["case_id"]: c for c in load_cases("dev")}
    table = FAKE_SYSTEMS if fake else SYSTEMS

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}_faults_{label}" + ("_fake" if fake else "")
    run_dir = out_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    from .llm import DEFAULT_MODEL
    from .planner import RETRY_WAITS_S
    config = {
        "run_id": run_id, "started_utc": stamp, "kind": "fault cases (F4)", "systems": systems, "repeats": repeats,
        "fault_ids": [c["fault_id"] for c in fault_cases], "model": DEFAULT_MODEL, "temperature": 0.0, "fake": fake,
        "git_commit": _git("rev-parse", "HEAD"), "git_uncommitted_changes": bool(_git("status", "--porcelain")),
        "split": "dev (fault cases)",
        "retry_policy": {"agent": f"retries with waits {RETRY_WAITS_S} s, then replan",
                         "agent_noplan": "documents loaded once (no retry); 1 retry per model call after 5 s"},
    }
    (run_dir / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")

    records = []
    with open(run_dir / "results.jsonl", "w", encoding="utf-8") as f:
        for fc in fault_cases:
            case = {**base[fc["base_case"]], "case_id": fc["fault_id"],
                    "expected_recommendation": fc["expected_recommendation"], "label_type": fc["fault_type"]}
            for r in range(repeats):
                for name in systems:
                    injector = FaultInjector([Fault(**spec) for spec in fc["faults"]], case["penn_doc"], case["rwth_doc"])

                    def system_with_faults(c, _fn=table[name], _inj=injector):
                        with injecting(_inj):
                            return _fn(c)

                    rec = {"run_id": run_id, "case_id": fc["fault_id"], "base_case": fc["base_case"], "system": name,
                           "repeat": r, "expected": fc["expected_recommendation"], "label_type": fc["fault_type"],
                           "recoverable": fc["recoverable"],
                           **run_one(system_with_faults, case, run_dir / "traces.jsonl", name, r)}
                    rec["acted_on_bad_data"] = injector.acted_on_bad_data()
                    rec["faults_triggered"] = sum(e["event"] in ("load_error", "timeout", "served_bad") for e in injector.log)
                    details = rec.get("details") or {}
                    rec["plan_versions"] = sum(v.get("version") != "final" for v in details.get("plan_versions", []))
                    rec["events"] = len(details.get("events", []))
                    if rec["acted_on_bad_data"]:
                        rec["passed"] = False
                    records.append(rec)
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    f.flush()
                    status = "PASS" if rec["passed"] else ("ERROR" if rec["error"] else "fail")
                    extra = " (judged broken data)" if rec["acted_on_bad_data"] else ""
                    print(f"{fc['fault_id']} r{r} {name:12s} -> {rec['recommendation']!s:24s} {status}{extra}  "
                          f"{rec['latency_s']:.1f}s  plans={rec['plan_versions']}")

    summary = summarize(records, systems, repeats)
    primary = [r for r in records if r["repeat"] == 0]
    summary["by_recoverable"] = {
        name: {("recoverable" if rec_flag else "unrecoverable"): {
            "n": sum(1 for r in primary if r["system"] == name and r["recoverable"] == rec_flag),
            "passes": sum(r["passed"] for r in primary if r["system"] == name and r["recoverable"] == rec_flag)}
            for rec_flag in (True, False)} for name in systems}
    summary["crashes"] = {name: sum(r["error"] is not None for r in primary if r["system"] == name) for name in systems}
    summary["judged_broken_data"] = {name: sum(r["acted_on_bad_data"] for r in primary if r["system"] == name) for name in systems}
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    text = format_summary(summary, config) + _format_extra(summary)
    (run_dir / "summary.md").write_text(text, encoding="utf-8")
    print()
    print(text)
    print(f"Saved to {run_dir}")
    return run_dir


def _format_extra(s: dict) -> str:
    lines = ["", "| system | recoverable passed | unrecoverable passed (stopped and said what is missing) | crashes | judged broken data |",
             "|---|---|---|---|---|"]
    for name, v in s["by_recoverable"].items():
        rec, unrec = v["recoverable"], v["unrecoverable"]
        lines.append(f"| {name} | {rec['passes']}/{rec['n']} | {unrec['passes']}/{unrec['n']} | "
                     f"{s['crashes'][name]} | {s['judged_broken_data'][name]} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    p = argparse.ArgumentParser(description="Run the F4 fault cases (planning agent vs agent without a plan).")
    p.add_argument("--systems", default="agent,agent_noplan")
    p.add_argument("--cases", default="", help="comma-separated fault ids, e.g. F01,T03")
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--label", default="")
    p.add_argument("--out", default=str(RESULTS_DIR))
    p.add_argument("--fake", action="store_true")
    a = p.parse_args()
    systems = [s.strip() for s in a.systems.split(",") if s.strip()]
    ids = [c.strip() for c in a.cases.split(",") if c.strip()] or None
    counts = Counter(c["fault_type"] for c in load_fault_cases())
    print(f"Fault cases: {dict(counts)}")
    run_faults(systems, ids, a.repeats, a.label or ("repeats" if a.repeats > 1 else "primary"), Path(a.out), a.fake)
    return 0


if __name__ == "__main__":
    sys.exit(main())
