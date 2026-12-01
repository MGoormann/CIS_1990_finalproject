"""Feature: F3 (multi-agent coordination).

Advocate, critic and controller (feature F3: multi-agent coordination).

Two agents with different jobs work on a shared BOARD (one row per RWTH learning outcome):

- The ADVOCATE argues, outcome by outcome, that the Penn course covers the RWTH module,
  and backs every claim with Penn quotes.
- The CRITIC reads the advocate's claims on the board and attacks them: is the quote real
  evidence for this outcome, or only a similar keyword, a mention, a different level?
  It accepts a claim or objects and says which verdict it thinks is right.

The CONTROLLER is plain Python code (not a model). It owns the board, decides who works
next and when to stop:

    round 1: advocate claims every outcome  -> critic reviews every claim
    round 2: only for outcomes the critic objected to:
             advocate concedes or defends with better quotes -> critic reviews the defences
    stop:    when the critic has no objection left, or after MAX_ROUNDS rounds.
             An objection still open at the end wins (the critic has the last word).

If an agent fails (after the retries of F4):
- advocate fails in round 1 -> stop with not_enough_information (nothing to judge)
- critic fails in round 1   -> keep the advocate's verdicts, marked "not reviewed"
- a round-2 call fails      -> the critic's round-1 objection stands

Steps 1-4 (load, check, extract) are the planning agent's (src/planner.py), so this system
gets the same error recovery; only the judging is split between two agents.
"""

from dataclasses import asdict, dataclass
from typing import Literal

from pydantic import BaseModel

from . import pipeline
from .llm import call_llm
from .planner import Planner, PlanStep, _finish, _stop, prepare, with_retries
from .trace import record_span

MAX_ROUNDS = 2
Verdict = Literal["full", "partial", "none"]

ADVOCATE_ROLE = (
    "You are the ADVOCATE. Your job is to make the strongest HONEST case that the Penn "
    "course covers each RWTH learning outcome. Look for the best evidence in the Penn text. "
    "Never invent evidence: if there is none, say 'none'. A critic will check your claims."
)
CRITIC_ROLE = (
    "You are the CRITIC. An advocate claims that a Penn course covers RWTH learning outcomes. "
    "Your job is to find weak claims. Check every claim against this list:\n"
    "(1) Every part: split the outcome into its parts (each method, skill or application it "
    "names). 'full' needs a Penn quote for EVERY part; if a part has no evidence, it is at most "
    "'partial'.\n"
    "(2) Depth: the Penn text must teach the content at a comparable depth. A topic that is only "
    "named, listed as a prerequisite or given as one item in a long list is not enough for 'full'.\n"
    "(3) Relevance: the quote must be about this outcome, not a neighbouring topic that shares a "
    "keyword.\n"
    "(4) Too low: if the evidence clearly supports MORE than the advocate claimed, object too.\n"
    "Accept a claim only if it passes all checks. Do not object just to object: a "
    "well-supported claim should be accepted."
)
VERDICT_SCALE = (
    "Verdicts: 'full' = the Penn text clearly shows the same content at a comparable level; "
    "'partial' = only touched on, or the level differs; 'none' = no evidence."
)


# ---------- what the agents answer (structured output) --------------------------------

class CriticItem(BaseModel):
    outcome_number: int
    decision: Literal["accept", "object"]
    verdict: Verdict  # the verdict the critic thinks is right
    objection: str  # empty if accepted


class CriticReview(BaseModel):
    reviews: list[CriticItem]


class Reply(BaseModel):
    outcome_number: int
    response: Literal["concede", "defend"]
    verdict: Verdict
    penn_quotes: list[str]
    reasoning: str


class ReplyList(BaseModel):
    replies: list[Reply]


# ---------- the shared board ------------------------------------------------------------

@dataclass
class BoardRow:
    n: int
    outcome: str
    advocate_verdict: str = ""
    rwth_quotes: list | None = None
    penn_quotes: list | None = None
    advocate_reasoning: str = ""
    critic_decision: str = ""  # accept | object | not reviewed
    critic_verdict: str = ""
    objection: str = ""
    reply: str = ""  # concede | defend (round 2)
    reply_reasoning: str = ""
    final_verdict: str = ""
    decided_by: str = ""  # why final_verdict is what it is
    status: str = "open"  # open | settled


def render_board(rows: list[BoardRow]) -> str:
    """The board as text, so both agents read the same shared information."""
    out = []
    for r in rows:
        out.append(f"{r.n}. OUTCOME: {r.outcome}")
        if r.advocate_verdict:
            out.append(f"   ADVOCATE CLAIM: {r.advocate_verdict} - {r.advocate_reasoning}")
            out.append("   PENN QUOTES: " + (" | ".join(f'"{q}"' for q in r.penn_quotes or []) or "(none)"))
        if r.critic_decision in ("accept", "object"):
            out.append(f"   CRITIC: {r.critic_decision} -> {r.critic_verdict}" + (f": {r.objection}" if r.objection else ""))
        if r.reply:
            out.append(f"   ADVOCATE REPLY: {r.reply} -> {r.advocate_verdict}: {r.reply_reasoning}")
    return "\n".join(out)


def _snapshot(rows: list[BoardRow], label: str) -> None:
    record_span("board", input=label, output=[asdict(r) for r in rows], latency_s=0.0, error=None)


def _handoff(p: Planner, frm: str, to: str, rows: list[BoardRow], why: str) -> None:
    nums = [r.n for r in rows]
    record_span("handoff", input={"from": frm, "to": to, "outcomes": nums}, output=why, latency_s=0.0, error=None)
    p.event(f"Handoff {frm} -> {to}: outcomes {nums} ({why})")


def _docs(rwth: str, penn: str) -> str:
    return "=== RWTH MODULE ===\n" + rwth + "\n\n=== PENN COURSE ===\n" + penn


# ---------- the two agents --------------------------------------------------------------

def advocate_claims(rows, rwth, penn):
    numbered = "\n".join(f"{r.n}. {r.outcome}" for r in rows)
    prompt = (
        f"{ADVOCATE_ROLE}\n\nOUTCOMES:\n{numbered}\n\n"
        "Give exactly one claim per outcome and set outcome_number to its number. "
        f"{VERDICT_SCALE} Support 'full' or 'partial' with at least one quote from the Penn text, "
        "and quote the RWTH sentence the outcome comes from. Quotes must be copied word for word "
        "from the documents; copy RWTH quotes from the RWTH MODULE text, never from the OUTCOMES list.\n\n"
        + _docs(rwth, penn))
    result = call_llm(prompt, system=pipeline.SYSTEM, schema=pipeline.JudgmentList, step="llm:advocate", max_retries=0)
    return result.parsed.judgments, result


def critic_review(rows, rwth, penn, round_no):
    prompt = (
        f"{CRITIC_ROLE}\n\nSHARED BOARD (outcomes {[r.n for r in rows]}):\n{render_board(rows)}\n\n"
        "Review the latest advocate claim of EVERY outcome on the board. Set outcome_number to its "
        "number. decision='accept' if the claim holds (verdict = the claimed verdict, empty objection); "
        "decision='object' if the claimed verdict is wrong: give the verdict you think is right and a "
        f"one-sentence objection naming the exact problem. {VERDICT_SCALE}\n\n" + _docs(rwth, penn))
    result = call_llm(prompt, system=pipeline.SYSTEM, schema=CriticReview, step="llm:critic", max_retries=0,
                      fault_tags={"round": round_no})
    return result.parsed.reviews, result


def advocate_reply(rows, rwth, penn):
    prompt = (
        f"{ADVOCATE_ROLE}\n\nThe critic objected to your claims below.\n\nSHARED BOARD:\n{render_board(rows)}\n\n"
        "For EVERY outcome on the board, set outcome_number and either response='concede' (you accept "
        "the critic's verdict; set verdict to it) or response='defend' (you keep or adjust your claim; give "
        "better word-for-word Penn quotes that answer the objection). Defend only if the Penn text really "
        f"supports you. {VERDICT_SCALE}\n\n" + _docs(rwth, penn))
    result = call_llm(prompt, system=pipeline.SYSTEM, schema=ReplyList, step="llm:advocate_reply", max_retries=0)
    return result.parsed.replies, result


def _by_number(items, rows):
    """Map the agent's answers to board rows (first answer per number wins, unknown numbers ignored)."""
    valid, out = {r.n for r in rows}, {}
    for item in items:
        if item.outcome_number in valid and item.outcome_number not in out:
            out[item.outcome_number] = item
    return out


# ---------- the controller --------------------------------------------------------------

def multi_agent_plan() -> list[PlanStep]:
    return [
        PlanStep("1", "load_document", "Load the RWTH module text (main source)"),
        PlanStep("2", "load_document", "Load the Penn course text (main source)"),
        PlanStep("3", "check_documents", "Check that both texts are usable (not empty, not an error page, not cut off, right course)"),
        PlanStep("4", "extract_outcomes", "Extract the RWTH learning outcomes word for word (model call)"),
        PlanStep("5", "advocate", "Advocate: claim coverage for every outcome with Penn quotes (model call)"),
        PlanStep("6", "critic", "Critic: review every claim on the board (model call)"),
        PlanStep("7", "controller", f"Controller: if objections remain, run round 2 (advocate replies, critic reviews); stop when no objection is left or after {MAX_ROUNDS} rounds"),
        PlanStep("8", "decide", "Check every quote in code and apply the recommendation rule"),
    ]


def _settle(row: BoardRow, verdict: str, why: str) -> None:
    row.final_verdict, row.decided_by, row.status = verdict, why, "settled"


def run_multi_agent(penn_doc: str, rwth_doc: str) -> pipeline.Report:
    p = Planner()
    p.steps = multi_agent_plan()
    p.write_plan("initial plan, written before the first tool call")
    prepared = prepare(p, penn_doc, rwth_doc)
    if isinstance(prepared, pipeline.Report):
        return prepared
    rwth, penn, outcomes, notes = prepared
    rows = [BoardRow(i, o) for i, o in enumerate(outcomes, 1)]
    rounds = 0

    # Step 5: the advocate claims every outcome
    step = p.step("5")
    _handoff(p, "controller", "advocate", rows, "round 1: claim every outcome")
    try:
        claims, call = with_retries(p, "advocate", "advocate claims", lambda: advocate_claims(rows, rwth, penn))
    except Exception:
        step.status = "failed"
        return _board_report(_stop(p, "the advocate's claims", "the advocate did not answer after all tries"), rows, rounds)
    p.calls.append(call)
    step.status = "done"
    rounds = 1
    got = _by_number(claims, rows)
    for r in rows:
        c = got.get(r.n)
        if c is None:
            r.advocate_verdict, r.rwth_quotes, r.penn_quotes = "none", [], []
            r.advocate_reasoning = "(the advocate made no claim for this outcome)"
        else:
            r.advocate_verdict, r.rwth_quotes, r.penn_quotes, r.advocate_reasoning = c.verdict, c.rwth_quotes, c.penn_quotes, c.reasoning
    _snapshot(rows, "after advocate round 1")

    # Step 6: the critic reviews every claim
    step = p.step("6")
    _handoff(p, "advocate", "critic", rows, "round 1: review every claim")
    try:
        reviews, call = with_retries(p, "critic", "critic review round 1", lambda: critic_review(rows, rwth, penn, 1))
        p.calls.append(call)
        step.status = "done"
    except Exception:
        step.status, step.note = "failed", "claims stay unreviewed"
        p.event("The critic failed; the controller keeps the advocate's verdicts, marked as not reviewed")
        notes.append("The critic failed, so the advocate's claims were not reviewed.")
        for r in rows:
            r.critic_decision = "not reviewed"
            _settle(r, r.advocate_verdict, "critic failed: advocate's claim kept without review")
        p.step("7").status, p.step("7").note = "skipped", "no review, so no second round"
        return _decide(p, rows, rwth, penn, notes, rounds)
    got = _by_number(reviews, rows)
    for r in rows:
        rv = got.get(r.n)
        if rv is None:
            r.critic_decision = "not reviewed"
            _settle(r, r.advocate_verdict, "critic gave no review: advocate's claim kept")
        elif rv.decision == "accept" or rv.verdict == r.advocate_verdict:
            r.critic_decision, r.critic_verdict = "accept", r.advocate_verdict
            _settle(r, r.advocate_verdict, "critic accepted the claim")
        else:
            r.critic_decision, r.critic_verdict, r.objection = "object", rv.verdict, rv.objection
    _snapshot(rows, "after critic round 1")

    # Step 7: the controller decides whether another round is needed
    ctrl = p.step("7")
    disputed = [r for r in rows if r.status == "open"]
    if not disputed:
        ctrl.status, ctrl.note = "done", "stopped after round 1: the critic accepted every claim"
        p.event("Controller: stop, no objection left")
        return _decide(p, rows, rwth, penn, notes, rounds)
    if rounds >= MAX_ROUNDS:  # (kept for clarity if MAX_ROUNDS is set to 1)
        for r in disputed:
            _settle(r, r.critic_verdict, "round limit reached: the critic's objection stands")
        ctrl.status, ctrl.note = "done", "stopped: round limit"
        return _decide(p, rows, rwth, penn, notes, rounds)

    p.event(f"Controller: {len(disputed)} objection(s) open, starting round 2")
    rounds = 2
    _handoff(p, "critic", "advocate", disputed, "round 2: concede or defend")
    try:
        replies, call = with_retries(p, "advocate", "advocate reply", lambda: advocate_reply(disputed, rwth, penn))
        p.calls.append(call)
    except Exception:
        for r in disputed:
            _settle(r, r.critic_verdict, "advocate reply failed: the critic's objection stands")
        ctrl.status, ctrl.note = "done", "advocate reply failed; objections stand"
        return _decide(p, rows, rwth, penn, notes, rounds)
    got = _by_number(replies, disputed)
    defended = []
    for r in disputed:
        rp = got.get(r.n)
        if rp is None or rp.response == "concede" or rp.verdict == r.critic_verdict:
            r.reply = "concede"
            r.reply_reasoning = rp.reasoning if rp else "(no reply)"
            _settle(r, r.critic_verdict, "advocate conceded to the critic")
        else:
            r.reply, r.reply_reasoning, r.advocate_verdict = "defend", rp.reasoning, rp.verdict
            r.penn_quotes = rp.penn_quotes or r.penn_quotes
            defended.append(r)
    _snapshot(rows, "after advocate reply")

    if defended:
        _handoff(p, "advocate", "critic", defended, "round 2: review the defences")
        try:
            reviews, call = with_retries(p, "critic", "critic review round 2", lambda: critic_review(defended, rwth, penn, 2))
            p.calls.append(call)
            got = _by_number(reviews, defended)
        except Exception:
            got = {}
            p.event("The critic failed in round 2; its round-1 objections stand")
        for r in defended:
            rv = got.get(r.n)
            if rv is not None and (rv.decision == "accept" or rv.verdict == r.advocate_verdict):
                r.critic_decision, r.critic_verdict, r.objection = "accept", r.advocate_verdict, ""
                _settle(r, r.advocate_verdict, "critic accepted the defence")
            else:
                if rv is not None:
                    r.critic_verdict, r.objection = rv.verdict, rv.objection
                _settle(r, r.critic_verdict, "objection still open after the last round: the critic has the last word")
        _snapshot(rows, "after critic round 2")
    ctrl.status, ctrl.note = "done", f"stopped after round {rounds}"
    p.event(f"Controller: stop after round {rounds} (round limit {MAX_ROUNDS})")
    return _decide(p, rows, rwth, penn, notes, rounds)


def _decide(p, rows, rwth, penn, notes, rounds) -> pipeline.Report:
    """Step 8: turn the settled board into judgments; quote check and rule are the shared ones."""
    judgments = [pipeline.OutcomeJudgment(
        outcome_number=r.n, verdict=r.final_verdict, rwth_quotes=r.rwth_quotes or [],
        penn_quotes=r.penn_quotes or [],
        reasoning=f"{r.decided_by}. Advocate: {r.advocate_reasoning}" + (f" Critic: {r.objection}" if r.objection else ""))
        for r in rows]
    report = pipeline.build_report([r.outcome for r in rows], judgments, rwth, penn, p.calls, notes)
    p.step("8").status = "done"
    return _board_report(_finish(p, report), rows, rounds)


def _board_report(report: pipeline.Report, rows: list[BoardRow], rounds: int) -> pipeline.Report:
    report.board = [asdict(r) for r in rows]
    report.rounds = rounds
    return report
