"""Cut single modules out of an RWTH module handbook PDF (used to write the F1 questions).

pdftotext in reading order gives, for each module page: the title line
"<Title> (Compulsory subject)", a few metadata lines, then the content and the learning
outcomes, then "Page N of M". We keep only the content and the learning outcomes (no
names of people, no exam details).

    python -m src.handbook "Thermodynamics I/II"     # print the module text
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WIMB = ROOT / "data" / "raw_sources" / "rwth_handbook" / "1838_BSWIMB_2020_en_WiSe2026.pdf"
METADATA = re.compile(r"^(\d{6,9}|Angelegt über.*|one semester|two semesters|three semesters|(winter|summer|winter/summer) semester|"
                      r"(Winter|Summer) semester \d{4}|-|Bachelor|Master|Bachelor/Master|V\d)$")


def handbook_text(pdf: Path = WIMB) -> str:
    if not shutil.which("pdftotext"):
        raise RuntimeError("pdftotext is needed but was not found on PATH.")
    out = subprocess.run(["pdftotext", "-enc", "UTF-8", str(pdf), "-"], capture_output=True, check=True)
    return out.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")


def module_text(title: str, text: str | None = None) -> str:
    """Content + learning outcomes of the first module page with this title."""
    text = text if text is not None else handbook_text()
    m = re.search(rf"^{re.escape(title)} \(Compulsory(?: elective)? subject\)\n(.*?)\nPage \d+ of \d+", text, re.S | re.M)
    if not m:
        raise KeyError(f"module {title!r} not found")
    lines = [line.strip() for line in m.group(1).splitlines()]
    body = [line for line in lines if line and not METADATA.match(line)]
    return f"{title}\n" + "\n".join(body)


if __name__ == "__main__":
    print(module_text(sys.argv[1]))
