"""Feature: core.

Offline tests for the live-input helpers of run_case.py and the handbook title search."""

import tempfile
import unittest
from pathlib import Path

import run_case
from src.catalog import PASSAGES_FILE
from src.handbook import find_module, module_titles

HANDBOOK = """Mechanics I (Compulsory subject)
4011020
Statics content.
Page 9 of 364
Mechanics II (Compulsory subject)
Strength content.
Page 10 of 364
Thermodynamics I/II (Compulsory subject)
Energy balances.
Page 17 of 364
"""


class HandbookSearchTests(unittest.TestCase):
    def test_titles(self):
        self.assertEqual(module_titles(HANDBOOK), ["Mechanics I", "Mechanics II", "Thermodynamics I/II"])

    def test_exact_then_unique_part(self):
        self.assertEqual(find_module("mechanics i", HANDBOOK), "Mechanics I")  # exact wins over "Mechanics II"
        self.assertEqual(find_module("thermo", HANDBOOK), "Thermodynamics I/II")

    def test_ambiguous_or_missing_names_the_candidates(self):
        with self.assertRaises(KeyError) as ctx:
            find_module("mechanics", HANDBOOK)
        self.assertIn("Mechanics II", str(ctx.exception))
        with self.assertRaises(KeyError):
            find_module("robotics", HANDBOOK)


class LiveInputTests(unittest.TestCase):
    def test_any_file_accepts_a_real_path_and_a_documents_path(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "syllabus.txt"
            f.write_text("text", encoding="utf-8")
            self.assertEqual(run_case.any_file(str(f)), str(f.resolve()))
        self.assertEqual(run_case.any_file("penn/MEAM3330.txt"), "penn/MEAM3330.txt")
        with self.assertRaises(SystemExit):
            run_case.any_file("does/not/exist.txt")

    def test_bad_course_code_is_refused(self):
        with self.assertRaises(SystemExit):
            run_case.penn_from_catalog("Thermodynamics")

    @unittest.skipUnless(PASSAGES_FILE.exists(), "needs the local catalog index (python -m src.retrieval build)")
    def test_catalog_course_becomes_a_snapshot_named_by_its_code(self):
        rel = run_case.penn_from_catalog("meam2030")
        self.assertEqual(rel, "live/penn/MEAM2030.txt")
        text = (run_case.DOCUMENTS_DIR / rel).read_text(encoding="utf-8")
        self.assertTrue(text.startswith("MEAM 2030 Thermodynamics"))
        self.assertIn("snapshot taken", text)


if __name__ == "__main__":
    unittest.main()
