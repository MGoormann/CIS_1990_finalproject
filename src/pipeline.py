"""Feature: core.

The agent's core steps: the prompts for extracting and judging outcomes, the quote check
and the recommendation rule (used by the final agent in planner.py). run_pipeline() is the
older simple agent without a plan, kept as the comparison system agent_noplan.

Steps: extract RWTH learning outcomes -> judge each outcome against the Penn text with
quotes -> verify every quote in code -> compute the recommendation with a fixed rule.
"""

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel

from .llm import LLMResult, call_llm
from .quotes import check_quotes, quote_in_source

SYSTEM = (
    "You compare a course from the University of Pennsylvania (Penn) with a module from "
    "RWTH Aachen to help decide whether the course can be credited. The documents may be "
    "in English or German. Be strict and honest: do not assume a match exists. "
    "Only quote text that appears word for word in the documents, in its original language."
)


class OutcomeList(BaseModel):
    outcomes: list[str]


class OutcomeJudgment(BaseModel):
    outcome_number: int  # 1-based position in the numbered list that was sent
    verdict: Literal["full", "partial", "none"]
    rwth_quotes: list[str]
    penn_quotes: list[str]
    reasoning: str


class JudgmentList(BaseModel):
    judgments: list[OutcomeJudgment]


class LeanJudgment(BaseModel):  # F7 fix: no RWTH quotes (the outcome itself is the RWTH evidence)
    outcome_number: int
    verdict: Literal["full", "partial", "none"]
    penn_quotes: list[str]
    reasoning: str


class LeanJudgmentList(BaseModel):
    judgments: list[LeanJudgment]


@dataclass
class OutcomeResult:
    outcome: str
    claimed_verdict: str  # what the model said
    verdict: str  # full | partial | none | unverified (claimed coverage without valid quote)
    rwth_quotes: list[str]
    penn_quotes: list[str]
    rwth_quotes_valid: list[bool]
    penn_quotes_valid: list[bool]
    reasoning: str


@dataclass
class Report:
    recommendation: str
    outcomes: list[OutcomeResult]
    any_invalid_quote: bool
    notes: list[str] = field(default_factory=list)
    model: str = ""
    llm_calls: int = 0
    prompt_tokens: int = 0
    output_tokens: int = 0
    llm_latency_s: float = 0.0
    plan_versions: list[dict] = field(default_factory=list)  # F4: every version of the plan
    events: list[str] = field(default_factory=list)          # F4: retries, failures, replans
    missing: str = ""                                         # F4: what was missing, if the agent stopped
    board: list[dict] = field(default_factory=list)           # F3: the shared advocate/critic board
    rounds: int = 0                                           # F3: advocate/critic rounds used


def extract_outcomes(rwth_text: str, max_retries: int = 1) -> tuple[list[str], LLMResult]:
    prompt = (
        "List the learning outcomes (competences, objectives) of the module below. Copy "
        "each one word for word from the document: do not shorten, reword or translate it. "
        "You may split a long sentence into its parts, but each part must be an exact copy "
        "of a piece of the text. If the document has no explicit learning outcomes, copy "
        "the content items instead. If it has neither, return an empty list.\n\n"
        "=== RWTH MODULE ===\n" + rwth_text
    )
    result = call_llm(prompt, system=SYSTEM, schema=OutcomeList, step="llm:extract_outcomes",
                      max_retries=max_retries)
    return [o.strip() for o in result.parsed.outcomes if o.strip()], result


COMPACT_RULE = (
    " Keep the answer short: reasoning is ONE sentence of at most 25 words; give at most 2 "
    "quotes per side, each a short exact phrase (at most 25 words) that shows the evidence."
)


def judge_outcomes(
    outcomes: list[str], rwth_text: str, penn_text: str, max_retries: int = 1, batch: str = "all",
    style: str = "full",
) -> tuple[list[OutcomeJudgment], LLMResult]:
    """Judge the given outcomes in one model call. Normally that is ALL outcomes; after a
    failure the planning agent may judge them in smaller parts (batch="part").

    style="compact" (the F7 fix, used by the final agent) asks for a one-sentence reasoning and
    at most 2 short quotes per side, because the judge's long output was the main cost.
    style="lean" (second F7 try, tried on dev and dropped, not used) also drops the RWTH quotes:
    the extracted outcome is used as the RWTH evidence (build_report checks it against the RWTH text).
    "full" is the version before the F7 fix (the comparison system agent_before)."""
    numbered = "\n".join(f"{i}. {o}" for i, o in enumerate(outcomes, 1))
    if style == "lean":
        return _judge_lean(outcomes, numbered, rwth_text, penn_text, max_retries, batch)
    prompt = (
        "Does the Penn course cover each of these RWTH learning outcomes?\n\n"
        f"OUTCOMES:\n{numbered}\n\n"
        "Give exactly one judgment per outcome and set outcome_number to its number. "
        "Answer 'full' only if the Penn text clearly shows the same content at a "
        "comparable level, 'partial' if it is only touched on or the level differs, "
        "'none' if there is no evidence. Support 'full' or 'partial' with at least one "
        "quote from the Penn text, and quote the RWTH sentence the outcome comes from. "
        "Quotes must be copied word for word from the documents. Copy RWTH quotes from "
        "the RWTH MODULE text below, never from the OUTCOMES list above. If there is no "
        "evidence, give an empty penn_quotes list."
        + (COMPACT_RULE if style == "compact" else "") + "\n\n"
        "=== RWTH MODULE ===\n" + rwth_text + "\n\n=== PENN COURSE ===\n" + penn_text
    )
    result = call_llm(prompt, system=SYSTEM, schema=JudgmentList, step="llm:judge_outcomes",
                      max_retries=max_retries,
                      fault_tags={"batch": batch, "n_outcomes": len(outcomes), "style": style})
    return result.parsed.judgments, result


def _judge_lean(outcomes, numbered, rwth_text, penn_text, max_retries, batch):
    prompt = (
        "Does the Penn course cover each of these RWTH learning outcomes?\n\n"
        f"OUTCOMES:\n{numbered}\n\n"
        "Give exactly one judgment per outcome and set outcome_number to its number. "
        "Answer 'full' only if the Penn text clearly shows the same content at a "
        "comparable level, 'partial' if it is only touched on or the level differs, "
        "'none' if there is no evidence. Support 'full' or 'partial' with at least one "
        "quote copied word for word from the PENN COURSE text; if there is no evidence, "
        "give an empty penn_quotes list. Keep the answer short: reasoning is ONE sentence "
        "of at most 25 words; give at most 2 Penn quotes, each a short exact phrase (at most "
        "25 words) that shows the evidence.\n\n"
        "=== RWTH MODULE ===\n" + rwth_text + "\n\n=== PENN COURSE ===\n" + penn_text
    )
    result = call_llm(prompt, system=SYSTEM, schema=LeanJudgmentList, step="llm:judge_outcomes",
                      max_retries=max_retries,
                      fault_tags={"batch": batch, "n_outcomes": len(outcomes), "style": "lean"})
    judgments = [OutcomeJudgment(
        outcome_number=j.outcome_number, verdict=j.verdict, penn_quotes=j.penn_quotes, reasoning=j.reasoning,
        rwth_quotes=[outcomes[j.outcome_number - 1]] if 1 <= j.outcome_number <= len(outcomes) else [])
        for j in result.parsed.judgments]
    return judgments, result


def align_judgments(n: int, judgments: list[OutcomeJudgment]) -> list[OutcomeJudgment | None]:
    """Put the judgments in outcome order. An outcome with no judgment gets None; if the
    model repeats a number, the first one wins; numbers outside 1..n are ignored."""
    aligned: list[OutcomeJudgment | None] = [None] * n
    for j in judgments:
        if 1 <= j.outcome_number <= n and aligned[j.outcome_number - 1] is None:
            aligned[j.outcome_number - 1] = j
    return aligned


POINTS = {"full": 1.0, "partial": 0.5, "none": 0.0, "unverified": 0.0}
RECOGNIZE_AT = 0.75  # average points needed for "recognize" (and no outcome left uncovered)
REJECT_BELOW = 0.25  # average points below which the answer is "reject"


def decide_recommendation(verdicts: list[str]) -> str:
    """Fixed rule (not the model): turn per-outcome verdicts into one recommendation.

    Each outcome earns points: full = 1, partial = 0.5, none or unverified = 0.
    - no outcomes, or more than half unverified       -> not_enough_information
    - average >= 0.75 and no outcome without coverage -> recognize
    - average < 0.25                                  -> reject
    - otherwise                                       -> partial
    (Changed on dev, 2026-11-28: before, "recognize" needed every outcome to be full.)
    """
    if not verdicts:
        return "not_enough_information"
    if sum(v == "unverified" for v in verdicts) * 2 > len(verdicts):
        return "not_enough_information"
    average = sum(POINTS[v] for v in verdicts) / len(verdicts)
    uncovered = any(v in ("none", "unverified") for v in verdicts)
    if average >= RECOGNIZE_AT and not uncovered:
        return "recognize"
    if average < REJECT_BELOW:
        return "reject"
    return "partial"


def run_pipeline(penn_text: str, rwth_text: str) -> Report:
    calls: list[LLMResult] = []
    notes: list[str] = []

    if not penn_text.strip() or not rwth_text.strip():
        return Report("not_enough_information", [], False, ["A document was empty."])

    outcomes, call = extract_outcomes(rwth_text)
    calls.append(call)
    if not outcomes:
        notes.append("No learning outcomes found in the RWTH document.")
    reworded = sum(not quote_in_source(o, rwth_text) for o in outcomes)
    if reworded:
        notes.append(f"{reworded} of {len(outcomes)} extracted outcomes are not word for word from the RWTH text.")

    aligned: list[OutcomeJudgment | None] = []
    if outcomes:
        judgments, call = judge_outcomes(outcomes, rwth_text, penn_text)
        calls.append(call)
        aligned = align_judgments(len(outcomes), judgments)
    return build_report(outcomes, aligned, rwth_text, penn_text, calls, notes)


def build_report(outcomes: list[str], aligned: list[OutcomeJudgment | None], rwth_text: str,
                 penn_text: str, calls: list[LLMResult], notes: list[str],
                 outcome_is_rwth_evidence: bool = False) -> Report:
    """Check every quote, apply the rule and assemble the report (shared by both agents).

    With outcome_is_rwth_evidence (lean judge, F7 fix) the outcome text is the RWTH quote; an
    outcome that is not word for word in the RWTH text is then "unverified", not just a note."""
    results: list[OutcomeResult] = []
    for outcome, judgment in zip(outcomes, aligned):
        if judgment is None:
            notes.append(f"No judgment returned for outcome: {outcome[:60]}")
            results.append(
                OutcomeResult(outcome, "missing", "unverified", [], [], [], [],
                              "The model returned no judgment for this outcome.")
            )
            continue
        rwth_ok = check_quotes(judgment.rwth_quotes, rwth_text)
        penn_ok = check_quotes(judgment.penn_quotes, penn_text)
        verdict = judgment.verdict
        if outcome_is_rwth_evidence and not quote_in_source(outcome, rwth_text):
            verdict = "unverified"  # its RWTH evidence is not in the RWTH text
            rwth_ok = []  # nothing was quoted from RWTH, so nothing counts as invented
        # Claiming coverage without at least one valid Penn quote is not accepted.
        if verdict in ("full", "partial") and not any(penn_ok):
            verdict = "unverified"
        results.append(
            OutcomeResult(
                outcome=outcome,
                claimed_verdict=judgment.verdict,
                verdict=verdict,
                rwth_quotes=judgment.rwth_quotes,
                penn_quotes=judgment.penn_quotes,
                rwth_quotes_valid=rwth_ok,
                penn_quotes_valid=penn_ok,
                reasoning=judgment.reasoning,
            )
        )

    return Report(
        recommendation=decide_recommendation([r.verdict for r in results]),
        outcomes=results,
        any_invalid_quote=any(not ok for r in results for ok in r.rwth_quotes_valid + r.penn_quotes_valid),
        notes=notes,
        model=calls[0].model if calls else "",
        llm_calls=len(calls),
        prompt_tokens=sum(c.prompt_tokens for c in calls),
        output_tokens=sum(c.output_tokens for c in calls),
        llm_latency_s=sum(c.latency_s for c in calls),
    )


def format_report(report: Report) -> str:
    lines = [f"RECOMMENDATION: {report.recommendation}", ""]
    for i, r in enumerate(report.outcomes, 1):
        lines.append(f"{i}. {r.outcome}")
        lines.append(f"   verdict: {r.verdict}" + (f" (model claimed: {r.claimed_verdict})" if r.verdict != r.claimed_verdict else ""))
        for q, ok in zip(r.rwth_quotes, r.rwth_quotes_valid):
            lines.append(f"   RWTH quote [{'ok' if ok else 'NOT IN SOURCE'}]: {q}")
        for q, ok in zip(r.penn_quotes, r.penn_quotes_valid):
            lines.append(f"   Penn quote [{'ok' if ok else 'NOT IN SOURCE'}]: {q}")
        lines.append(f"   reasoning: {r.reasoning}")
    for note in report.notes:
        lines.append(f"NOTE: {note}")
    if report.plan_versions:
        latest = report.plan_versions[-1]
        written = sum(v["version"] != "final" for v in report.plan_versions)
        lines.append("")
        lines.append(f"PLAN ({latest['reason']}; {written} plan version(s) written):")
        for s in latest["steps"]:
            lines.append(f"   {s['n']}. [{s['status']}] {s['description']}" + (f" - {s['note']}" if s["note"] else ""))
    for event in report.events:
        lines.append(f"EVENT: {event}")
    if report.board:
        lines.append("")
        lines.append(f"BOARD (advocate vs critic, {report.rounds} round(s)):")
        for b in report.board:
            lines.append(f"   {b['n']}. advocate {b['advocate_verdict'] or '-'} | critic {b['critic_decision'] or '-'}"
                         f"{' -> ' + b['critic_verdict'] if b['critic_decision'] == 'object' else ''}"
                         f"{' | reply ' + b['reply'] if b['reply'] else ''} | final {b['final_verdict'] or '-'} ({b['decided_by']})")
    if report.missing:
        lines.append(f"MISSING: {report.missing}")
    lines.append("")
    lines.append(
        f"{report.llm_calls} model calls, {report.prompt_tokens} prompt + {report.output_tokens} "
        f"output tokens, {report.llm_latency_s:.1f}s model time ({report.model})"
    )
    return "\n".join(lines)
