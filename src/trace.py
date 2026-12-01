"""Feature: F7 (observability).

Tracing (feature F7, Observability): a record of every step the agent takes.

A *trace* is one run of one system on one case. It consists of *spans*: one line per step
(a model call, a document load, a quote check). Each span stores the input, the output,
how long it took, and the token counts, so you can later see why a run was slow,
expensive or wrong. Spans are written as JSON lines (one JSON object per line) to a file.

Fields that do not apply to a step (for example token counts of a document load) are
stored as null, which means "not applicable / unavailable".

Usage:
    with tracing(path, trace_id="case01:agent:r0", case_id="case01", system="agent"):
        ... everything that calls record_span() is written to `path` ...
"""

import contextvars
import json
import re
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_TEXT_CHARS = 20_000  # long texts are cut so trace files stay readable

# Patterns that must never end up in a trace file (handout F7: "redact sensitive values").
_SECRET_PATTERNS = [
    (re.compile(r"AIza[0-9A-Za-z_\-]{20,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"(?i)(api[_-]?key\s*[=:]\s*)\S+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+"), r"\1[REDACTED]"),
    (re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"), "[REDACTED_EMAIL]"),
]


def redact(value: Any) -> Any:
    """Remove API keys, tokens and e-mail addresses from strings (also inside lists/dicts)."""
    if isinstance(value, str):
        for pattern, replacement in _SECRET_PATTERNS:
            value = pattern.sub(replacement, value)
        if len(value) > MAX_TEXT_CHARS:
            value = value[:MAX_TEXT_CHARS] + f" ...[cut, {len(value)} chars in total]"
        return value
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items()}
    return value


class Trace:
    def __init__(self, path: Path, trace_id: str, meta: dict):
        self.path = Path(path)
        self.trace_id = trace_id
        self.meta = meta
        self._next_span = 1
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, step: str, fields: dict) -> None:
        with self._lock:
            span = {
                "trace_id": self.trace_id,
                "span_id": self._next_span,
                "step": step,
                "time_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                **self.meta,
                **redact(fields),
            }
            self._next_span += 1
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(span, ensure_ascii=False) + "\n")


_current: contextvars.ContextVar[Trace | None] = contextvars.ContextVar("current_trace", default=None)


@contextmanager
def tracing(path: Path, trace_id: str, **meta):
    token = _current.set(Trace(path, trace_id, meta))
    try:
        yield
    finally:
        _current.reset(token)


def record_span(step: str, **fields) -> None:
    """Write one span to the active trace. Does nothing if no trace is active."""
    trace = _current.get()
    if trace is not None:
        trace.write(step, fields)
