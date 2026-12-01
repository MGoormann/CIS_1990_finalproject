"""Feature: F4 (planning and error recovery).

Fault injection for feature F4 (planning and error recovery).

To test whether the agent recovers from problems, we cause the problems on purpose:
a tool fails, a model call times out, or a document comes back broken. This happens only
inside an `injecting(...)` block, so normal runs are never affected.

Routes: every document in this project is a saved copy. The "primary" route stands for
the live source (the website), the "backup" route for the dated local snapshot. A fault
can break only the primary route (the agent can recover by switching to the backup) or
both routes (the agent cannot recover and must say what is missing).

Fault kinds:
- load_error: loading a document raises an error (`times` times, 0 = every time)
- timeout:    a model call raises a (simulated) timeout before reaching Gemini
- bad_data:   a document is returned broken (empty, error page, cut off, garbled, wrong course)
"""

import contextvars
from contextlib import contextmanager
from dataclasses import dataclass, field


class SimulatedToolFailure(OSError):
    pass


class SimulatedTimeout(TimeoutError):
    pass


ERROR_PAGE = ("<html><head><title>404 Not Found</title></head><body><h1>Not Found</h1>"
              "<p>The requested URL was not found on this server.</p></body></html>")


def _garble(text: str) -> str:
    # every third letter becomes the replacement character, as after a broken encoding
    return "".join("�" if i % 3 == 0 and c.isalpha() else c for i, c in enumerate(text))


@dataclass
class Fault:
    kind: str                      # load_error | timeout | bad_data
    target: str                    # "penn" / "rwth", or a model step such as "llm:judge_outcomes"
    times: int = 0                 # load_error / timeout: how many calls fail; 0 = every call
    route: str = "primary"         # load_error / bad_data: "primary" or "both"
    mode: str = ""                 # bad_data: empty | error_page | truncated | garbled | wrong_course
    replacement_doc: str = ""      # bad_data wrong_course: the other course's document
    only_full_batch: bool = False  # timeout: only the judge call with ALL outcomes times out
    used: int = 0


@dataclass
class FaultInjector:
    faults: list[Fault]
    penn_doc: str
    rwth_doc: str
    log: list[dict] = field(default_factory=list)  # what was served, for grading

    def _side(self, relative_path: str) -> str | None:
        if relative_path == self.penn_doc:
            return "penn"
        if relative_path == self.rwth_doc:
            return "rwth"
        return None

    def apply_load(self, relative_path: str, route: str, text: str, read) -> str:
        side = self._side(relative_path)
        for f in self.faults:
            if f.target != side or f.kind not in ("load_error", "bad_data"):
                continue
            if f.route == "primary" and route != "primary":
                continue
            if f.kind == "load_error" and (f.times == 0 or f.used < f.times):
                f.used += 1
                self.log.append({"event": "load_error", "side": side, "route": route})
                raise SimulatedToolFailure(f"simulated tool failure loading {relative_path} ({route})")
            if f.kind == "bad_data":
                self.log.append({"event": "served_bad", "side": side, "route": route, "mode": f.mode})
                return {
                    "empty": lambda: "",
                    "error_page": lambda: ERROR_PAGE,
                    "truncated": lambda: text[: max(40, len(text) // 6)],
                    "garbled": lambda: _garble(text),
                    "wrong_course": lambda: read(f.replacement_doc),
                }[f.mode]()
        self.log.append({"event": "served_good", "side": side, "route": route})
        return text

    def apply_llm(self, step: str, tags: dict) -> None:
        for f in self.faults:
            if f.kind != "timeout" or f.target != step:
                continue
            if f.only_full_batch and tags.get("batch") != "all":
                continue
            if f.times == 0 or f.used < f.times:
                f.used += 1
                self.log.append({"event": "timeout", "step": step})
                raise SimulatedTimeout(f"simulated timeout in {step}")
        self.log.append({"event": "llm_call", "step": step})

    def acted_on_bad_data(self) -> bool:
        """True if a model judged while the last document served for some side was broken."""
        last: dict[str, str] = {}
        for e in self.log:
            if e["event"] in ("served_bad", "served_good"):
                last[e["side"]] = e["event"]
            if e["event"] == "llm_call" and e["step"] in ("llm:judge_outcomes", "llm:baseline", "llm:advocate"):
                if "served_bad" in last.values():
                    return True
        return False


_active: contextvars.ContextVar[FaultInjector | None] = contextvars.ContextVar("active_faults", default=None)


@contextmanager
def injecting(injector: FaultInjector):
    token = _active.set(injector)
    try:
        yield injector
    finally:
        _active.reset(token)


def on_load(relative_path: str, route: str, text: str, read) -> str:
    injector = _active.get()
    return text if injector is None else injector.apply_load(relative_path, route, text, read)


def on_llm(step: str, tags: dict | None) -> None:
    injector = _active.get()
    if injector is not None:
        injector.apply_llm(step, tags or {})
