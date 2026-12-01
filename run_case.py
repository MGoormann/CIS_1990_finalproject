"""Feature: core.

Run the agent on one case, or on any Penn course / RWTH module pair.

    python run_case.py case01                                   # a case from eval/cases.csv
    python run_case.py --penn-code "MEAM 2030" --rwth-module "Thermodynamics I/II"
    python run_case.py --penn-code "MEAM 2030" --rwth-doc rwth/Waerme_und_Stoffuebertragung_I.txt
    python run_case.py --penn-file my_syllabus.pdf --rwth-file module.txt
    python run_case.py case21 --multi                           # the advocate + critic variant (F3)

Runs the final (planning) agent, prints its report and plan, and writes a trace of every step
to results/run_case/ (features F4 and F7).

Inputs for a new pair (only how the input is found; the agent itself is the frozen one):
- --penn-code: the course text from the saved Penn catalog passages (needs data/index/)
- --rwth-module: a module from the RWTH WiMB handbook, matched by (part of) its title
- --penn-doc / --rwth-doc: a document already in data/documents/, e.g. rwth/Regelungstechnik.txt
- --penn-file / --rwth-file: any txt, md, html or pdf file on this computer
A course or module taken from the catalog or the handbook is saved as a dated snapshot in
data/documents/live/ (git-ignored) and then loaded by the agent's normal document tool.
"""

import argparse
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from src.documents import DOCUMENTS_DIR, load_case
from src.multiagent import run_multi_agent
from src.pipeline import format_report
from src.planner import run_planned_agent
from src.trace import tracing

ROOT = Path(__file__).resolve().parent
TRACE_DIR = ROOT / "results" / "run_case"
LIVE_DIR = DOCUMENTS_DIR / "live"


def _snapshot(side: str, name: str, text: str, source: str) -> str:
    """Save a fetched text as a dated snapshot; return its path relative to data/documents/."""
    folder = LIVE_DIR / side
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.txt"
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    path.write_text(f"{text}\n\n[Source: {source}; snapshot taken {stamp}]\n", encoding="utf-8")
    return path.relative_to(DOCUMENTS_DIR).as_posix()


def penn_from_catalog(code: str) -> str:
    from src.catalog import load_passages

    m = re.match(r"^\s*([A-Za-z]{2,5})\s*-?\s*(\d{4})\s*$", code)
    if not m:
        raise SystemExit(f"Not a Penn course code: {code!r} (expected e.g. 'MEAM 2030')")
    norm = f"{m.group(1).upper()} {m.group(2)}"
    parts = [p["text"] for p in load_passages() if p["code"] == norm]
    if not parts:
        raise SystemExit(f"{norm} is not in the Penn catalog 2026-27 (search with: python -m src.retrieval search \"...\")")
    # the file name carries the course code, so the agent's wrong-course check works too
    return _snapshot("penn", norm.replace(" ", ""), "\n".join(parts), "Penn catalog 2026-27 (catalog.upenn.edu)")


def rwth_from_handbook(query: str) -> str:
    from src.handbook import cached_modules, find_module

    try:
        title = find_module(query)
    except KeyError as error:
        raise SystemExit(str(error).strip('"'))
    name = re.sub(r"[^A-Za-z0-9]+", "_", title).strip("_")
    return _snapshot("rwth", name, cached_modules()[title], "RWTH module handbook BSWIMB 2020, WiSe 2026/27")


def any_file(path: str, side: str = "penn") -> str:
    p = Path(path).expanduser()
    if p.is_file() and p.suffix.lower() == ".pdf":  # convert here, so no PDF tool is needed on the PATH
        from src.pdftools import pdf_to_text
        return _snapshot(side, re.sub(r"[^A-Za-z0-9]+", "_", p.stem), pdf_to_text(p, layout=True), f"file {p.name}")
    if p.is_file():
        return str(p.resolve())  # the document tool accepts absolute paths
    if (DOCUMENTS_DIR / path).is_file():
        return path
    raise SystemExit(f"File not found: {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the credit-transfer agent on one case or on any pair.")
    parser.add_argument("case_id", nargs="?", help="a case_id from eval/cases.csv, for example case01")
    penn = parser.add_mutually_exclusive_group()
    penn.add_argument("--penn-code", help="Penn course code from the catalog, e.g. 'MEAM 2030'")
    penn.add_argument("--penn-doc", help="a Penn document in data/documents/, e.g. penn/MEAM3330.txt")
    penn.add_argument("--penn-file", help="any Penn course file (txt, md, html, pdf)")
    rwth = parser.add_mutually_exclusive_group()
    rwth.add_argument("--rwth-module", help="RWTH module title (or part of it) from the WiMB handbook")
    rwth.add_argument("--rwth-doc", help="an RWTH document in data/documents/, e.g. rwth/Statistik.txt")
    rwth.add_argument("--rwth-file", help="any RWTH module file (txt, md, html, pdf)")
    parser.add_argument("--expected", choices=["recognize", "partial", "reject", "not_enough_information"],
                        help="optional: the answer you expect, to compare")
    parser.add_argument("--multi", action="store_true", help="use advocate + critic + controller (F3)")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")  # the Windows terminal cannot show every character

    new_pair = any([args.penn_code, args.penn_doc, args.penn_file, args.rwth_module, args.rwth_doc, args.rwth_file])
    if args.case_id and new_pair:
        parser.error("give either a case_id or a new pair, not both")
    if args.case_id:
        case = load_case(args.case_id)
        penn_doc, rwth_doc, expected, label = case["penn_doc"], case["rwth_doc"], case["expected_recommendation"], args.case_id
    elif new_pair:
        if not (args.penn_code or args.penn_doc or args.penn_file) or not (args.rwth_module or args.rwth_doc or args.rwth_file):
            parser.error("a new pair needs one Penn input (--penn-code/--penn-doc/--penn-file) "
                         "and one RWTH input (--rwth-module/--rwth-doc/--rwth-file)")
        penn_doc = (penn_from_catalog(args.penn_code) if args.penn_code else
                    args.penn_doc if args.penn_doc else any_file(args.penn_file, "penn"))
        rwth_doc = (rwth_from_handbook(args.rwth_module) if args.rwth_module else
                    args.rwth_doc if args.rwth_doc else any_file(args.rwth_file, "rwth"))
        expected, label = args.expected, "live"
        print(f"Penn input: {penn_doc}\nRWTH input: {rwth_doc}\n")
    else:
        parser.error("give a case_id (e.g. case01) or a new pair (see --help)")

    system = "multiagent" if args.multi else "agent"
    run = run_multi_agent if args.multi else run_planned_agent
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    trace_path = TRACE_DIR / f"{stamp}_{label}.jsonl"
    with tracing(trace_path, f"{label}:{system}:run_case", case_id=label, system=system, repeat=0):
        report = run(penn_doc, rwth_doc)

    print(format_report(report))
    print()
    quotes_ok = not report.any_invalid_quote
    rel = trace_path.relative_to(ROOT)
    if expected:
        ok = report.recommendation == expected
        print(f"Expected: {expected}   Got: {report.recommendation}")
        print(f"Recommendation matches: {ok}   All quotes real: {quotes_ok}")
    else:
        print(f"Got: {report.recommendation}   All quotes real: {quotes_ok}")
        ok = True
    print(f"Trace: {rel}")
    print(f"       (inspect it with: python -m src.traces {rel} --show)")
    return 0 if ok and quotes_ok else 1


if __name__ == "__main__":
    sys.exit(main())
