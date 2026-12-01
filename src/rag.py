"""Feature: F1 (retrieval).

Answer "which Penn courses match this RWTH module?" with or without retrieval (F1).

- without retrieval: Gemini answers from what it remembers about Penn (no catalog text).
- with retrieval:    the search (hybrid by default, chosen BEFORE any evaluation) finds
                     the top K passages; Gemini must pick from them and quote them.

Code then checks the answer: are the named course codes real catalog courses, and (in
the evaluation) is the first one a right answer?

    python -m src.rag --rwth rwth/Waerme_und_Stoffuebertragung_I.txt
    python -m src.rag --rwth rwth/Waerme_und_Stoffuebertragung_I.txt --no-retrieval
"""

import argparse
import re
import sys
import time

from pydantic import BaseModel

from .llm import LLMResult, call_llm
from .quotes import quote_in_source

K = 5
SYSTEM = (
    "You help RWTH Aachen students find University of Pennsylvania (Penn) courses that could be "
    "credited for an RWTH module. Be honest: if no course is a good match, say so."
)


class Match(BaseModel):
    code: str  # e.g. "MEAM 3330"
    quote: str  # word for word from the passage (empty without retrieval)


class MatchAnswer(BaseModel):
    matches: list[Match]  # best first, at most 3; empty if none fits
    reasoning: str


def normalize_code(code: str) -> str:
    m = re.match(r"^\s*([A-Za-z]{2,5})\s*-?\s*(\d{3,4})", code)
    return f"{m.group(1).upper()} {m.group(2)}" if m else code.strip().upper()


def find_matches(rwth_text: str, use_retrieval: bool = True, method: str = "hybrid", k: int = K,
                 searcher=None, subjects=None, max_level: int = 9000) -> dict:
    start = time.perf_counter()
    hits = []
    if use_retrieval:
        if searcher is None:
            from .retrieval import Searcher
            searcher = Searcher(need_embeddings=method in ("embedding", "hybrid"))
        hits = searcher.search(rwth_text, method, k, subjects, 0, max_level)
        context = "\n\n".join(f"[{h.rank}] {h.text}" for h in hits)
        prompt = ("Below is an RWTH module and the Penn catalog passages a search found for it.\n"
                  "Pick the Penn courses (at most 3, best first) that could be credited for this module, "
                  "using ONLY these passages. For each, give its course code and one quote copied word for "
                  "word from its passage that shows the match. If none fits, return an empty list.\n\n"
                  f"=== RWTH MODULE ===\n{rwth_text}\n\n=== PENN PASSAGES ===\n{context}")
    else:
        prompt = ("Which University of Pennsylvania courses (at most 3, best first) could be credited for "
                  "the RWTH module below? Give each course code exactly as Penn writes it (for example "
                  "'MEAM 3330'). Leave quote empty. If you do not know a fitting course, return an empty list.\n\n"
                  f"=== RWTH MODULE ===\n{rwth_text}")
    result: LLMResult = call_llm(prompt, system=SYSTEM, schema=MatchAnswer, step="llm:find_matches")
    codes = [normalize_code(m.code) for m in result.parsed.matches][:3]
    by_code = {h.code: h for h in hits}
    quotes_ok = [quote_in_source(m.quote, by_code[normalize_code(m.code)].text)
                 if normalize_code(m.code) in by_code and m.quote else not use_retrieval
                 for m in result.parsed.matches[:3]]
    return {"codes": codes, "retrieved": [h.code for h in hits],
            "retrieved_also": {h.code: h.also_offered_as for h in hits},
            "quotes_ok": quotes_ok, "reasoning": result.parsed.reasoning,
            "prompt_tokens": result.prompt_tokens, "output_tokens": result.output_tokens,
            "embed_tokens": getattr(searcher, "last_query_tokens", 0) if use_retrieval and method in ("embedding", "hybrid") else 0,
            "latency_s": round(time.perf_counter() - start, 2), "model": result.model}


def main() -> int:
    from dotenv import load_dotenv

    from .documents import load_document

    load_dotenv()
    sys.stdout.reconfigure(errors="replace")  # the Windows terminal cannot show every character
    ap = argparse.ArgumentParser(description="Find Penn courses for an RWTH module (F1).")
    ap.add_argument("--rwth", required=True, help="an RWTH document in data/documents/, e.g. rwth/X.txt")
    ap.add_argument("--no-retrieval", action="store_true")
    ap.add_argument("--method", default="hybrid")
    a = ap.parse_args()
    out = find_matches(load_document(a.rwth), use_retrieval=not a.no_retrieval, method=a.method)
    print("retrieved:", out["retrieved"])
    print("answer:   ", out["codes"], "quotes ok:", out["quotes_ok"])
    print("reasoning:", out["reasoning"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
