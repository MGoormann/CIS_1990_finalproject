"""Feature: core (convenience).

A simple menu for using the agent without remembering commands:  python menu.py

Every option runs one of the project's normal commands (shown before it runs), so the
menu adds no agent logic of its own: the agent is the frozen one in src/planner.py.
Press Enter on an empty prompt to go back.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DOCS = ROOT / "data" / "documents"
RESULTS = {
    "Final test run (25 test cases, all systems)": "results/20261129T033845Z_test_final",
    "Test repeats (5 cases x 3)": "results/20261129T034309Z_test_final_repeats",
    "F4 fault cases (planning agent vs no plan)": "results/20261129T194412Z_faults_final",
    "F1 retrieval and find mode": "results/20261129T193636Z_retrieval",
}


# ---------- small helpers ---------------------------------------------------------------

def ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return ""


def pick(title: str, options: list[str]) -> int | None:
    """Show numbered options; return the chosen index, or None to go back."""
    print(f"\n{title}")
    for i, o in enumerate(options, 1):
        print(f"  {i}. {o}")
    while True:
        answer = ask("Choose a number (Enter = back): ")
        if not answer:
            return None
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return int(answer) - 1
        print(f"  Please type a number from 1 to {len(options)}.")


def run(args: list[str]) -> None:
    """Run a project command and show it first, so you also learn the command itself."""
    shown = " ".join(f'"{a}"' if " " in a else a for a in args)
    print(f"\n> python {shown}\n", flush=True)
    subprocess.run([sys.executable, *args], cwd=ROOT)
    ask("\nPress Enter to return to the menu ")


def latest_trace() -> Path | None:
    traces = sorted((ROOT / "results" / "run_case").glob("*.jsonl"))
    return traces[-1] if traces else None


def documents(side: str) -> list[str]:
    return sorted(p.name for p in (DOCS / side).glob("*.txt"))


# ---------- choosing inputs -------------------------------------------------------------

def choose_case() -> str | None:
    sys.path.insert(0, str(ROOT))
    from src.cases import load_cases

    cases = load_cases()
    rows = [f"{c['case_id']}  {c['split']:4s}  {c['label_type']:11s} expected {c['expected_recommendation']:10s} "
            f"{Path(c['penn_doc']).stem} vs {Path(c['rwth_doc']).stem}" for c in cases]
    i = pick("Which case? (dev = used while building, test = the held-out cases)", rows)
    return None if i is None else cases[i]["case_id"]


def choose_penn() -> list[str] | None:
    i = pick("Which Penn course?", ["Type a Penn course code from the catalog (e.g. MEAM 2030)",
                                    "One of the Penn documents in this project",
                                    "A file on this computer (txt, html or pdf)"])
    if i == 0:
        code = ask("Penn course code: ")
        return ["--penn-code", code] if code else None
    if i == 1:
        docs = documents("penn")
        j = pick("Which Penn document?", docs)
        return None if j is None else ["--penn-doc", f"penn/{docs[j]}"]
    if i == 2:
        path = ask("Full path of the file: ").strip('"')
        return ["--penn-file", path] if path else None
    return None


def choose_rwth_module() -> str | None:
    """A module title from the WiMB handbook, asked again until exactly one module matches."""
    sys.path.insert(0, str(ROOT))
    from src.handbook import find_module

    while True:
        query = ask("RWTH module title or part of it (Enter = back): ")
        if not query:
            return None
        try:
            title = find_module(query)
            print(f"  -> {title}")
            return title
        except KeyError as error:
            print("  " + str(error).strip('"'))
        except Exception as error:  # e.g. the handbook cache is missing on another computer
            print(f"  The handbook is not available here ({error}).")
            return None


def choose_rwth() -> list[str] | None:
    i = pick("Which RWTH module?", ["Type a module title from the RWTH WiMB handbook (part of it is enough)",
                                    "One of the RWTH documents in this project",
                                    "A file on this computer (txt, html or pdf)"])
    if i == 0:
        title = choose_rwth_module()
        return ["--rwth-module", title] if title else None
    if i == 1:
        docs = documents("rwth")
        j = pick("Which RWTH document?", docs)
        return None if j is None else ["--rwth-doc", f"rwth/{docs[j]}"]
    if i == 2:
        path = ask("Full path of the file: ").strip('"')
        return ["--rwth-file", path] if path else None
    return None


def choose_pair_or_case() -> list[str] | None:
    i = pick("What should the agent compare?", ["A case from my case set (with its expected answer)",
                                                "A new pair: any Penn course + any RWTH module"])
    if i == 0:
        case = choose_case()
        return [case] if case else None
    if i == 1:
        penn = choose_penn()
        if not penn:
            return None
        rwth = choose_rwth()
        if not rwth:
            return None
        expected = pick("Do you expect a certain answer? (optional, for comparison)",
                        ["No", "recognize", "partial", "reject", "not_enough_information"])
        extra = [] if not expected else ["--expected", ["recognize", "partial", "reject", "not_enough_information"][expected - 1]]
        return penn + rwth + extra
    return None


# ---------- the menu actions ------------------------------------------------------------

def credit_check(multi: bool = False) -> None:
    args = choose_pair_or_case()
    if args:
        run(["run_case.py", *args] + (["--multi"] if multi else []))


def find_courses() -> None:
    i = pick("Which RWTH module should get Penn matches?", ["A module from the RWTH WiMB handbook",
                                                           "One of the RWTH documents in this project"])
    if i == 0:
        title = choose_rwth_module()
        if not title:
            return
        sys.path.insert(0, str(ROOT))
        from run_case import rwth_from_handbook
        run(["-m", "src.find_mode", "--rwth", rwth_from_handbook(title)])
    elif i == 1:
        docs = documents("rwth")
        j = pick("Which RWTH document?", docs)
        if j is not None:
            run(["-m", "src.find_mode", "--rwth", f"rwth/{docs[j]}"])


def search_catalog() -> None:
    query = ask("What to search for (e.g. heat transfer, Bilanzierung, linear optimization): ")
    if not query:
        return
    methods = ["embedding (meaning, works across languages)", "hybrid (words + meaning)", "bm25 (words)", "tfidf (words)"]
    i = pick("Which search method?", methods)
    if i is not None:
        run(["-m", "src.retrieval", "search", query, "--method", methods[i].split()[0]])


def look_at_trace() -> None:
    trace = latest_trace()
    if not trace:
        print("\nNo trace yet: run a credit check first.")
        return
    rel = str(trace.relative_to(ROOT))
    i = pick(f"Latest trace: {rel}", ["The steps (one line each, with time and tokens)",
                                      "The steps with inputs and outputs (prompts and answers)",
                                      "Only the model calls with inputs and outputs",
                                      "Cost and time by step type"])
    extra = [[], ["--show"], ["--step", "llm", "--show"], ["--breakdown"]]
    if i is not None:
        run(["-m", "src.traces", rel, *extra[i]])


def show_results() -> None:
    names = list(RESULTS)
    i = pick("Which saved results?", names)
    if i is None:
        return
    summary = ROOT / RESULTS[names[i]] / "summary.md"
    print(f"\n{summary.relative_to(ROOT)}\n")
    print(summary.read_text(encoding="utf-8") if summary.exists() else "(not found)")
    ask("\nPress Enter to return to the menu ")


def list_modules() -> None:
    run(["-m", "src.handbook", "--list"])


def run_tests() -> None:
    run(["-m", "unittest", "discover", "tests"])


ACTIONS = [
    ("Credit check: does a Penn course count for an RWTH module? (final agent)", credit_check),
    ("Credit check with advocate + critic (F3)", lambda: credit_check(multi=True)),
    ("Find Penn courses for an RWTH module (F1 find mode)", find_courses),
    ("Search the Penn catalog (F1)", search_catalog),
    ("Look at the trace of the last run (F7)", look_at_trace),
    ("Show saved results (test run, faults, retrieval)", show_results),
    ("List all RWTH modules in the WiMB handbook", list_modules),
    ("Run the offline tests (free, no API calls)", run_tests),
]


def main() -> int:
    sys.stdout.reconfigure(errors="replace")  # the Windows terminal cannot show every character
    while True:
        i = pick("=== Credit Transfer Agent: main menu ===", [a[0] for a in ACTIONS] + ["Quit"])
        if i is None or i == len(ACTIONS):
            print("Bye.")
            return 0
        ACTIONS[i][1]()


if __name__ == "__main__":
    sys.exit(main())
