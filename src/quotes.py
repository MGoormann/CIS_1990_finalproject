"""Feature: core.

Exact quote checking: is a quote really in the source document?

This is plain string matching, no model involved. Only whitespace, upper/lower case and
typographic characters (curly quotes, different dashes, non-breaking spaces) are ignored,
so a quote that was reworded, shortened with "...", or invented is NOT accepted.
(Case is ignored since 2026-11-28: a capital letter at the start of a quote is formatting,
not invention; see eval/dev_changes.md.)
"""

import re
import time
import unicodedata

from .trace import record_span

_REPLACEMENTS = {
    "‘": "'", "’": "'", "‚": "'", "‛": "'",
    "“": '"', "”": '"', "„": '"',
    "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-", "−": "-",
    "­": "",  # soft hyphen
}


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    for old, new in _REPLACEMENTS.items():
        text = text.replace(old, new)
    return re.sub(r"\s+", " ", text).strip()


def quote_in_source(quote: str, source: str) -> bool:
    """True if the (non-empty) quote appears word for word in the source (any case)."""
    q = normalize(quote).casefold()
    if not q:
        return False
    return q in normalize(source).casefold()


def check_quotes(quotes: list[str], source: str) -> list[bool]:
    start = time.perf_counter()
    results = [quote_in_source(q, source) for q in quotes]
    record_span("check:quotes", input=quotes, output=results,
                latency_s=round(time.perf_counter() - start, 5), error=None)
    return results
