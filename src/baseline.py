"""Feature: core.

The baseline: the simplest thing most people would try first.

One single Gemini call gets both documents and answers directly (proposal, Section 3).
It uses the same model, the same system text and the same documents as the agent, and
its quotes are checked the same way, so the comparison is fair (handout, Section 4.2).
"""

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel

from .llm import call_llm
from .pipeline import SYSTEM
from .quotes import check_quotes


class BaselineAnswer(BaseModel):
    recommendation: Literal["recognize", "partial", "reject", "not_enough_information"]
    rwth_quotes: list[str]
    penn_quotes: list[str]
    reasoning: str


@dataclass
class BaselineResult:
    recommendation: str
    any_invalid_quote: bool
    rwth_quotes: list[str] = field(default_factory=list)
    penn_quotes: list[str] = field(default_factory=list)
    rwth_quotes_valid: list[bool] = field(default_factory=list)
    penn_quotes_valid: list[bool] = field(default_factory=list)
    reasoning: str = ""
    model: str = ""
    llm_calls: int = 0
    prompt_tokens: int = 0
    output_tokens: int = 0
    llm_latency_s: float = 0.0


def run_baseline(penn_text: str, rwth_text: str) -> BaselineResult:
    prompt = (
        "Can the Penn course be credited for the RWTH module? Answer 'recognize' if it "
        "covers the module's learning outcomes, 'partial' if it covers only some of them, "
        "'reject' if it does not cover them, and 'not_enough_information' if the documents "
        "do not allow a decision. Support your answer with quotes copied word for word "
        "from both documents.\n\n"
        "=== RWTH MODULE ===\n" + rwth_text + "\n\n=== PENN COURSE ===\n" + penn_text
    )
    result = call_llm(prompt, system=SYSTEM, schema=BaselineAnswer, step="llm:baseline")
    answer: BaselineAnswer = result.parsed
    rwth_ok = check_quotes(answer.rwth_quotes, rwth_text)
    penn_ok = check_quotes(answer.penn_quotes, penn_text)
    return BaselineResult(
        recommendation=answer.recommendation,
        any_invalid_quote=not all(rwth_ok + penn_ok),
        rwth_quotes=answer.rwth_quotes,
        penn_quotes=answer.penn_quotes,
        rwth_quotes_valid=rwth_ok,
        penn_quotes_valid=penn_ok,
        reasoning=answer.reasoning,
        model=result.model,
        llm_calls=1,
        prompt_tokens=result.prompt_tokens,
        output_tokens=result.output_tokens,
        llm_latency_s=result.latency_s,
    )
