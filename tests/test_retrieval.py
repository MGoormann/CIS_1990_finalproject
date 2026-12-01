"""Feature: F1 (retrieval).

Offline tests for retrieval (feature F1): catalog splitting, word search, filters,
hybrid fusion, and the answer check. A tiny made-up catalog and fake embeddings are used,
so nothing is downloaded or paid for.  Run:  python -m unittest discover tests
"""

import unittest
from unittest import mock

import numpy as np

import src.retrieval as retrieval
from src.catalog import MAX_WORDS, OVERLAP_WORDS, WINDOW_WORDS, parse_courses, split_passages
from src.rag import normalize_code
from src.retrieval import Searcher, build_word_index, tokenize
from src.run_retrieval import expand_gold, language

FILLER = " ".join(["general"] * 20)
CATALOG = f"""Some program page text
MEAM 3330 Heat and Mass Transfer Conduction, convection and radiation; design of heat exchangers. {FILLER} Spring 1 Course Unit
MEAM 3330 Heat and Mass Transfer (a repeat on a program page) {FILLER} 1 Course Unit
OIDD 4150 Product Design Tools and methods for creating new products, prototyping. {FILLER} Also Offered As: MEAM 4150 1 Course Unit
MEAM 4150 Product Design Tools and methods for creating new products, prototyping. {FILLER} Also Offered As: OIDD 4150 1 Course Unit
ECON 0100 Introduction to Micro Economics Supply, demand, markets, consumer choice and firms. {FILLER} 1 Course Unit
CBE 6510 Advanced Heat Transport Graduate heat transfer, convection and radiation in depth. {FILLER} 1 Course Unit
MEAM 100 short table row 1 Course Unit
"""


def make_searcher(passages, vectors=None):
    s = Searcher.__new__(Searcher)  # skip loading files from disk
    s.passages, s.words, s.vectors, s.last_query_tokens = passages, build_word_index(passages), vectors, 0
    return s


class CatalogTests(unittest.TestCase):
    def test_one_course_per_code_and_fields(self):
        courses = {c["code"]: c for c in parse_courses(CATALOG)}
        self.assertEqual(sorted(courses), ["CBE 6510", "ECON 0100", "MEAM 3330", "MEAM 4150", "OIDD 4150"])
        self.assertNotIn("repeat", courses["MEAM 3330"]["text"])  # first occurrence wins
        self.assertEqual(courses["MEAM 3330"]["level"], 3000)
        self.assertEqual(courses["OIDD 4150"]["also_offered_as"], ["MEAM 4150"])

    def test_long_course_is_cut_into_overlapping_windows(self):
        words = [f"w{i}" for i in range(MAX_WORDS + 150)]
        course = {"code": "MEAM 9999", "subject": "MEAM", "number": 9999, "level": 9000, "units": 1.0,
                  "also_offered_as": [], "text": " ".join(words)}
        parts = split_passages(course)
        self.assertGreater(len(parts), 1)
        self.assertEqual(len(parts[0]["text"].split()), WINDOW_WORDS)
        second = parts[1]["text"].split()
        self.assertEqual(second[:2], ["MEAM", "9999"])  # every window names its course
        self.assertEqual(second[3], words[WINDOW_WORDS - OVERLAP_WORDS])  # overlap with the window before
        self.assertEqual(len(split_passages({**course, "text": "short text"})), 1)


class WordSearchTests(unittest.TestCase):
    def setUp(self):
        self.passages = [p for c in parse_courses(CATALOG) for p in split_passages(c)]
        self.s = make_searcher(self.passages)

    def test_ligatures_are_normalized(self):
        self.assertEqual(tokenize("ﬁnite elements"), ["finite", "elements"])

    def test_tfidf_and_bm25_find_the_heat_course(self):
        for method in ("tfidf", "bm25"):
            hits = self.s.search("heat exchangers convection radiation", method, 2)
            self.assertIn(hits[0].code, {"MEAM 3330", "CBE 6510"}, method)

    def test_filters_by_subject_and_level(self):
        hits = self.s.search("heat convection radiation", "bm25", 5, subjects=["MEAM"])
        self.assertEqual([h.code for h in hits], ["MEAM 3330"])
        hits = self.s.search("heat convection radiation", "bm25", 5, max_level=5000)
        self.assertNotIn("CBE 6510", [h.code for h in hits])

    def test_results_are_per_course(self):
        hits = self.s.search("products prototyping", "bm25", 5)
        self.assertEqual(len({h.code for h in hits}), len(hits))


class EmbeddingAndHybridTests(unittest.TestCase):
    def setUp(self):
        self.passages = [p for c in parse_courses(CATALOG) for p in split_passages(c)]
        codes = [p["code"] for p in self.passages]
        vecs = np.eye(len(codes), dtype=np.float32)  # each passage points in its own direction
        self.s = make_searcher(self.passages, vecs)
        self.econ = codes.index("ECON 0100")

    def fake_embed(self, texts, task):
        v = np.zeros((1, len(self.passages)), dtype=np.float32)
        v[0, self.econ] = 1.0  # the "meaning" of the query is the economics course
        return v, 7

    def test_embedding_finds_meaning_without_shared_words(self):
        with mock.patch.object(retrieval, "_embed", self.fake_embed):
            hits = self.s.search("Volkswirtschaftslehre Einführung", "embedding", 3)
        self.assertEqual(hits[0].code, "ECON 0100")
        self.assertEqual(self.s.last_query_tokens, 7)

    def test_hybrid_combines_both_lists(self):
        with mock.patch.object(retrieval, "_embed", self.fake_embed):
            hits = self.s.search("heat convection radiation", "hybrid", 5)
        codes = [h.code for h in hits]
        self.assertIn("ECON 0100", codes)  # from the embedding list
        self.assertIn("MEAM 3330", codes)  # from the word list


class AnswerCheckTests(unittest.TestCase):
    def test_codes_are_normalized(self):
        self.assertEqual(normalize_code("meam3330"), "MEAM 3330")
        self.assertEqual(normalize_code("OIDD-4150: Product Design"), "OIDD 4150")

    def test_cross_listed_codes_count_as_right(self):
        s = make_searcher([p for c in parse_courses(CATALOG) for p in split_passages(c)])
        self.assertEqual(expand_gold(["MEAM 4150"], s), {"MEAM 4150", "OIDD 4150"})

    def test_language_guess(self):
        self.assertEqual(language("Die Studierenden lernen die Grundlagen der Thermodynamik und der Energie " * 3), "German")
        self.assertEqual(language("Students learn the basics of thermodynamics and energy " * 3), "English")


if __name__ == "__main__":
    unittest.main()
