"""Feature: helper for F1 and the live inputs (reads PDFs).

Find and run pdftotext (poppler), also when it is only installed with Git for Windows."""

import os
import shutil
import subprocess
from pathlib import Path

KNOWN_PLACES = [
    r"C:\Program Files\Git\mingw64\bin\pdftotext.exe",
    r"C:\Program Files (x86)\Git\mingw64\bin\pdftotext.exe",
]


def pdftotext_path() -> str:
    """pdftotext on the PATH, else in the usual Git for Windows folder, else $PDFTOTEXT."""
    on_path = shutil.which("pdftotext")
    if on_path:
        return on_path
    from_env = os.environ.get("PDFTOTEXT")
    if from_env and Path(from_env).is_file():
        return from_env
    for place in KNOWN_PLACES:
        if Path(place).is_file():
            return place
    raise RuntimeError("pdftotext was not found. Install poppler, or Git for Windows (it includes pdftotext), "
                       "or set the PDFTOTEXT environment variable to its full path.")


def pdf_to_text(pdf: Path, layout: bool = False) -> str:
    args = [pdftotext_path(), "-enc", "UTF-8"] + (["-layout"] if layout else []) + [str(pdf), "-"]
    out = subprocess.run(args, capture_output=True, check=True)
    return out.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")
