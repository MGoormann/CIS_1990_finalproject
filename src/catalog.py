"""Cut the Penn catalog PDF into passages for search (feature F1).

How the catalog is split (the documented passage rule of F1):
- pdftotext in reading order puts every course on ONE line that starts with its code
  ("MEAM 3330 ...") and ends with its course units ("1 Course Unit"). Each such line is
  one course.
- A course of up to MAX_WORDS words is ONE passage (most courses: median 118 words).
- A longer course is cut into windows of WINDOW_WORDS words that overlap by OVERLAP_WORDS
  words, so a sentence at a cut is still whole in one of the two windows. Every window
  starts with the course code, so each passage says which course it belongs to.
- Each passage keeps fields for filtering: subject (MEAM), number (3330), level (3000),
  and the cross-listed codes ("Also Offered As: OIDD 4110").

    python -m src.catalog            # writes data/index/passages.jsonl and prints counts
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG_PDF = ROOT / "data" / "raw_sources" / "penn_catalog" / "2026-2027-all.pdf"
INDEX_DIR = ROOT / "data" / "index"
PASSAGES_FILE = INDEX_DIR / "passages.jsonl"

MAX_WORDS = 250
WINDOW_WORDS = 200
OVERLAP_WORDS = 50

COURSE_LINE = re.compile(r"^([A-Z]{2,5}) (\d{4}) (.+?)\s*(\d+(?:\.\d+)?) Course Units?$")
ALSO_OFFERED = re.compile(r"Also Offered As:\s*((?:[A-Z]{2,5} \d{4}(?:,\s*)?)+)")


def catalog_text(pdf: Path = CATALOG_PDF) -> str:
    if not shutil.which("pdftotext"):
        raise RuntimeError("pdftotext is needed to read the catalog PDF but was not found on PATH.")
    out = subprocess.run(["pdftotext", "-enc", "UTF-8", str(pdf), "-"], capture_output=True, check=True)
    return out.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")


def parse_courses(text: str) -> list[dict]:
    """One dict per course (first occurrence of each code wins; later ones are repeats in
    program pages)."""
    courses: dict[str, dict] = {}
    for line in text.splitlines():
        line = line.strip()
        m = COURSE_LINE.match(line)
        if not m or len(line) < 80:  # short matches are table rows, not course descriptions
            continue
        subject, number, body, units = m.groups()
        code = f"{subject} {number}"
        if code in courses:
            continue
        also = ALSO_OFFERED.search(body)
        courses[code] = {
            "code": code, "subject": subject, "number": int(number), "level": int(number) // 1000 * 1000,
            "units": float(units), "text": f"{code} {body}",
            "also_offered_as": [c.strip() for c in also.group(1).split(",")] if also else [],
        }
    return list(courses.values())


def split_passages(course: dict) -> list[dict]:
    words = course["text"].split()
    if len(words) <= MAX_WORDS:
        pieces = [words]
    else:
        step = WINDOW_WORDS - OVERLAP_WORDS
        pieces = [words[i:i + WINDOW_WORDS] for i in range(0, len(words) - OVERLAP_WORDS, step)]
        pieces = [pieces[0]] + [[course["code"], "(continued)"] + p for p in pieces[1:]]
    fields = {k: course[k] for k in ("code", "subject", "number", "level", "units", "also_offered_as")}
    return [{"passage_id": f"{course['code'].replace(' ', '')}#{i}", "part": i, **fields, "text": " ".join(p)}
            for i, p in enumerate(pieces)]


def build_passages(pdf: Path = CATALOG_PDF, out: Path = PASSAGES_FILE) -> list[dict]:
    passages = [p for c in parse_courses(catalog_text(pdf)) for p in split_passages(c)]
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for p in passages:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    return passages


def load_passages(path: Path = PASSAGES_FILE) -> list[dict]:
    if not path.exists():
        raise SystemExit(f"{path} is missing. Build it first:  python -m src.retrieval build")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def main() -> int:
    passages = build_passages()
    courses = {p["code"] for p in passages}
    print(f"{len(courses)} courses -> {len(passages)} passages "
          f"({sum(p['part'] > 0 for p in passages)} extra windows for long courses) in {PASSAGES_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
