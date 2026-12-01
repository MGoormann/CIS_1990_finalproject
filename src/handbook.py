"""Feature: F1 (retrieval) and the demo's live inputs.

Cut single modules out of an RWTH module handbook PDF (used to write the F1 questions).

pdftotext in reading order gives, for each module page: the title line
"<Title> (Compulsory subject)", a few metadata lines, then the content and the learning
outcomes, then "Page N of M". We keep only the content and the learning outcomes (no
names of people, no exam details).

    python -m src.handbook "Thermodynamics I/II"     # print the module text
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WIMB = ROOT / "data" / "raw_sources" / "rwth_handbook" / "1838_BSWIMB_2020_en_WiSe2026.pdf"
CACHE = ROOT / "data" / "index" / "rwth_wimb_modules.json"  # all modules, saved once (git-ignored)
METADATA = re.compile(r"^(\d{6,9}|Angelegt über.*|one semester|two semesters|three semesters|(winter|summer|winter/summer) semester|"
                      r"(Winter|Summer) semester \d{4}|-|Bachelor|Master|Bachelor/Master|V\d)$")


def handbook_text(pdf: Path = WIMB) -> str:
    from .pdftools import pdf_to_text

    return pdf_to_text(pdf)


def module_text(title: str, text: str | None = None) -> str:
    """Content + learning outcomes of the first module page with this title."""
    text = text if text is not None else handbook_text()
    m = re.search(rf"^{re.escape(title)} \(Compulsory(?: elective)? subject\)\n(.*?)\nPage \d+ of \d+", text, re.S | re.M)
    if not m:
        raise KeyError(f"module {title!r} not found")
    lines = [line.strip() for line in m.group(1).splitlines()]
    body = [line for line in lines if line and not METADATA.match(line)]
    return f"{title}\n" + "\n".join(body)


def build_cache() -> dict[str, str]:
    """Read the handbook PDF once and save every module's text, so later lookups need no PDF tool."""
    import json

    text = handbook_text()
    modules = {}
    for t in module_titles(text):
        try:
            modules[t] = module_text(t, text)
        except KeyError:  # a title line without a normal module page after it
            pass
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(modules, ensure_ascii=False, indent=1), encoding="utf-8")
    return modules


def cached_modules() -> dict[str, str]:
    import json

    return json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else build_cache()


def module_titles(text: str | None = None) -> list[str]:
    """All module titles in the handbook (each module page starts with one)."""
    if text is None:
        return sorted(cached_modules())
    titles = re.findall(r"^(.+?) \(Compulsory(?: elective)? subject\)$", text, re.M)
    return sorted(set(t.strip() for t in titles if t.strip()))


def find_module(query: str, text: str | None = None) -> str:
    """The one module title that matches `query` (exact, else containing it; case ignored).
    Raises KeyError with the candidates if there is none or more than one."""
    titles = module_titles(text)
    q = query.strip().lower()
    exact = [t for t in titles if t.lower() == q]
    if exact:
        return exact[0]
    hits = [t for t in titles if q in t.lower()]
    if len(hits) == 1:
        return hits[0]
    raise KeyError(f"{len(hits)} modules match {query!r}" + (": " + "; ".join(hits[:15]) if hits else
                   ". List them with: python -m src.handbook --list"))


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    if sys.argv[1:] == ["--build-cache"]:
        print(f"{len(build_cache())} modules saved to {CACHE}")
    elif sys.argv[1:] == ["--list"]:
        print("\n".join(module_titles()))
    else:
        print(cached_modules()[find_module(sys.argv[1])])
