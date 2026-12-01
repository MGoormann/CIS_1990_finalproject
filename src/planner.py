"""Feature: F4 (planning and error recovery); this is the final agent.

The planning agent (feature F4: planning and error recovery). This is the final agent.

Before its first tool call it writes down a numbered plan. It then works through the
plan step by step. When a step fails it does not carry on blindly:

1. It retries steps that are safe to repeat (they only read, they change nothing), and
   it waits longer before each new try: 1 s, then 2 s, then 4 s.
2. If a step still fails, it writes a NEW version of the plan, for example
   "load the backup copy" or "judge the outcomes in two smaller calls".
3. If nothing works, it stops and answers "not_enough_information", saying exactly what
   is missing, instead of guessing.

Every plan version and every event (failure, wait, replan) is saved in the report and in
the trace, so a run can be explained afterwards.
"""

import re
import time
from dataclasses import asdict, dataclass

from . import pipeline
from .documents import load_document
from .llm import LLMResult
from .quotes import normalize, quote_in_source
from .trace import record_span

SLEEP = time.sleep  # tests replace this so they do not really wait
RETRY_WAITS_S = [1.0, 2.0, 4.0]  # wait longer before each retry (doubling)
SAFE_TO_REPEAT = {  # why repeating each action is safe
    "load_document": "it only reads a saved file",
    "extract_outcomes": "it only asks the model a question and changes nothing",
    "judge_outcomes": "it only asks the model a question and changes nothing",
    "advocate": "it only asks the model a question and changes nothing",
    "critic": "it only asks the model a question and changes nothing",
}
JUDGE_STYLE = "compact"  # F7 fix: short judge answers ("full" = before the fix; "lean" was tried on dev and dropped)
MIN_DOCUMENT_CHARS = 250  # shorter texts are treated as cut off
SIDE_NAME = {"penn": "Penn course", "rwth": "RWTH module"}


@dataclass
class PlanStep:
    n: str
    action: str
    description: str
    status: str = "planned"  # planned | done | failed | skipped
    note: str = ""


class Planner:
    def __init__(self) -> None:
        self.steps: list[PlanStep] = []
        self.versions: list[dict] = []
        self.events: list[str] = []
        self.calls: list[LLMResult] = []

    def write_plan(self, reason: str) -> None:
        version = {"version": len(self.versions) + 1, "reason": reason, "steps": [asdict(s) for s in self.steps]}
        self.versions.append(version)
        record_span("plan", input=reason, output=version["steps"], latency_s=0.0, error=None)

    def step(self, n: str) -> PlanStep:
        return next(s for s in self.steps if s.n == n)

    def event(self, text: str) -> None:
        self.events.append(text)
        record_span("event", input=None, output=text, latency_s=0.0, error=None)

    def replan(self, after_n: str, new_steps: list[PlanStep], reason: str) -> None:
        i = next(i for i, s in enumerate(self.steps) if s.n == after_n)
        self.steps[i + 1:i + 1] = new_steps
        self.event(f"Replanning: {reason}")
        self.write_plan(reason)


def initial_plan() -> list[PlanStep]:
    return [
        PlanStep("1", "load_document", "Load the RWTH module text (main source)"),
        PlanStep("2", "load_document", "Load the Penn course text (main source)"),
        PlanStep("3", "check_documents", "Check that both texts are usable (not empty, not an error page, not cut off, right course)"),
        PlanStep("4", "extract_outcomes", "Extract the RWTH learning outcomes word for word (model call)"),
        PlanStep("5", "judge_outcomes", "Judge all outcomes against the Penn text in one call (model call)"),
        PlanStep("6", "decide", "Check every quote in code and apply the recommendation rule"),
    ]


def with_retries(planner: Planner, action: str, label: str, fn):
    """Run fn; if it fails and the action is safe to repeat, wait longer and try again."""
    last_error: Exception | None = None
    for attempt, wait in enumerate([0.0] + RETRY_WAITS_S, start=1):
        if wait:
            planner.event(f"{label}: waiting {wait:.0f} s before try {attempt} "
                          f"(safe to repeat because {SAFE_TO_REPEAT[action]})")
            SLEEP(wait)
        try:
            return fn()
        except Exception as error:
            last_error = error
            planner.event(f"{label}: try {attempt} failed ({type(error).__name__}: {str(error)[:120]})")
            if action not in SAFE_TO_REPEAT:
                break
    raise last_error


def _course_code(relative_path: str) -> str | None:
    """penn/MEAM3330.txt -> 'MEAM 3330' (used to spot a wrong course)."""
    m = re.match(r"^([A-Z]{2,5})(\d{3,4})$", relative_path.rsplit("/", 1)[-1].split(".")[0])
    return f"{m.group(1)} {m.group(2)}" if m else None


def check_document(text: str, side: str, relative_path: str) -> list[str]:
    """Return the problems that make a text unusable (empty list = usable)."""
    problems = []
    stripped = text.strip()
    if not stripped:
        return ["the text is empty"]
    if len(stripped) < MIN_DOCUMENT_CHARS:
        problems.append(f"the text is only {len(stripped)} characters long (probably cut off)")
    if re.search(r"(?i)<html|\b404\b|not found|access denied|forbidden", stripped):
        problems.append("the text looks like an error page, not a course description")
    if stripped.count("�") > max(3, len(stripped) // 100):
        problems.append("the text contains many broken characters (encoding problem)")
    code = _course_code(relative_path) if side == "penn" else None
    if code and code not in normalize(stripped) and code.replace(" ", "") not in stripped:
        problems.append(f"the text does not mention {code} (wrong course?)")
    return problems


def _load_backup(p: Planner, side: str, path: str, after_n: str, reason: str) -> str | None:
    step = PlanStep(f"{after_n}b", "load_document", f"Load the {SIDE_NAME[side]} text from the backup copy (dated snapshot)")
    p.replan(after_n, [step], reason)
    try:
        text = with_retries(p, "load_document", f"load {side} (backup)", lambda: load_document(path, "backup"))
    except Exception:
        step.status, step.note = "failed", "backup copy failed after all tries"
        return None
    step.status = "done"
    return text


def _stop(p: Planner, missing: str, reason: str) -> pipeline.Report:
    for s in p.steps:
        if s.status == "planned":
            s.status = "skipped"
    p.event(f"Stopping without a judgment: {missing} is missing because {reason}")
    return _finish(p, pipeline.Report("not_enough_information", [], False,
                                      [f"Not enough information: {missing} is missing because {reason}."]), missing)


def _finish(p: Planner, report: pipeline.Report, missing: str = "") -> pipeline.Report:
    report.plan_versions = p.versions + [{"version": "final", "reason": "status after execution",
                                          "steps": [asdict(s) for s in p.steps]}]
    report.events = list(p.events)
    report.missing = missing
    report.model = p.calls[0].model if p.calls else report.model
    report.llm_calls = len(p.calls)
    report.prompt_tokens = sum(c.prompt_tokens for c in p.calls)
    report.output_tokens = sum(c.output_tokens for c in p.calls)
    report.llm_latency_s = sum(c.latency_s for c in p.calls)
    return report


def prepare(p: Planner, penn_doc: str, rwth_doc: str):
    """Steps 1-4 (shared with the multi-agent system of F3): load, check and extract.
    Returns (rwth, penn, outcomes, notes), or a finished Report if the agent had to stop."""
    paths = {"rwth": rwth_doc, "penn": penn_doc}
    texts: dict[str, str] = {}
    used_backup: set[str] = set()

    # Steps 1 and 2: load both documents (retry; if that fails, replan to the backup copy)
    for n, side in (("1", "rwth"), ("2", "penn")):
        step = p.step(n)
        try:
            texts[side] = with_retries(p, "load_document", f"load {side} (main source)",
                                       lambda side=side: load_document(paths[side], "primary"))
            step.status = "done"
        except Exception:
            step.status, step.note = "failed", "main source failed after all tries"
            text = _load_backup(p, side, paths[side], n, f"the main source of the {SIDE_NAME[side]} text failed")
            if text is None:
                return _stop(p, f"the {SIDE_NAME[side]} text", "it could not be loaded from the main source or the backup copy")
            texts[side] = text
            used_backup.add(side)

    # Step 3: check that the texts are usable (if not, replan to the backup copy)
    check = p.step("3")
    for side in ("rwth", "penn"):
        problems = check_document(texts[side], side, paths[side])
        if not problems:
            continue
        p.event(f"The {SIDE_NAME[side]} text is not usable: {'; '.join(problems)}")
        if side in used_backup:
            check.status = "failed"
            return _stop(p, f"a usable {SIDE_NAME[side]} text", f"the backup copy is not usable ({'; '.join(problems)})")
        text = _load_backup(p, side, paths[side], "3",
                            f"the {SIDE_NAME[side]} text is not usable ({'; '.join(problems)})")
        if text is None:
            check.status = "failed"
            return _stop(p, f"a usable {SIDE_NAME[side]} text", "the backup copy could not be loaded")
        problems = check_document(text, side, paths[side])
        if problems:
            check.status = "failed"
            return _stop(p, f"a usable {SIDE_NAME[side]} text", f"the backup copy is not usable either ({'; '.join(problems)})")
        texts[side] = text
        used_backup.add(side)
    check.status = "done"
    rwth, penn = texts["rwth"], texts["penn"]

    # Step 4: extract the outcomes (retry with longer waits)
    extract = p.step("4")
    try:
        outcomes, call = with_retries(p, "extract_outcomes", "extract outcomes",
                                      lambda: pipeline.extract_outcomes(rwth, max_retries=0))
    except Exception:
        extract.status = "failed"
        return _stop(p, "the list of learning outcomes", "the model did not answer the outcome extraction after all tries")
    p.calls.append(call)
    extract.status = "done"
    if not outcomes:
        extract.note = "no outcomes found"
        return _stop(p, "the list of learning outcomes", "the RWTH text contains no learning outcomes or content items")
    notes = []
    reworded = sum(not quote_in_source(o, rwth) for o in outcomes)
    if reworded:
        notes.append(f"{reworded} of {len(outcomes)} extracted outcomes are not word for word from the RWTH text.")
    return rwth, penn, outcomes, notes


def run_planned_agent(penn_doc: str, rwth_doc: str, judge_style: str = JUDGE_STYLE) -> pipeline.Report:
    p = Planner()
    p.steps = initial_plan()
    p.write_plan("initial plan, written before the first tool call")
    prepared = prepare(p, penn_doc, rwth_doc)
    if isinstance(prepared, pipeline.Report):
        return prepared
    rwth, penn, outcomes, notes = prepared

    # Step 5: judge all outcomes in one call; if that keeps failing, replan into two smaller calls
    judge = p.step("5")
    try:
        judgments, call = with_retries(p, "judge_outcomes", "judge all outcomes",
                                       lambda: pipeline.judge_outcomes(outcomes, rwth, penn, max_retries=0, batch="all", style=judge_style))
        p.calls.append(call)
        aligned = pipeline.align_judgments(len(outcomes), judgments)
        judge.status = "done"
    except Exception:
        judge.status, judge.note = "failed", "one call for all outcomes failed after all tries"
        half = (len(outcomes) + 1) // 2
        parts = [(0, half), (half, len(outcomes))] if len(outcomes) > 1 else [(0, 1)]
        new_steps = [PlanStep(f"5{chr(ord('a') + i)}", "judge_outcomes",
                              f"Judge outcomes {a + 1}-{b} in a smaller call (model call)")
                     for i, (a, b) in enumerate(parts)]
        p.replan("5", new_steps, "judging all outcomes in one call failed; split it into smaller calls")
        aligned = []
        for step, (a, b) in zip(new_steps, parts):
            subset = outcomes[a:b]
            try:
                judgments, call = with_retries(
                    p, "judge_outcomes", f"judge outcomes {a + 1}-{b}",
                    lambda subset=subset: pipeline.judge_outcomes(subset, rwth, penn, max_retries=0, batch="part", style=judge_style))
                p.calls.append(call)
                aligned += pipeline.align_judgments(len(subset), judgments)
                step.status = "done"
            except Exception:
                step.status, step.note = "failed", "these outcomes stay unverified"
                aligned += [None] * len(subset)

    # Step 6: check every quote in code and decide with the fixed rule
    report = pipeline.build_report(outcomes, aligned, rwth, penn, p.calls, notes,
                                   outcome_is_rwth_evidence=judge_style == "lean")
    p.step("6").status = "done"
    return _finish(p, report)
