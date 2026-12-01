"""Feature: F1 (retrieval).

Search over the Penn catalog passages (feature F1: retrieval).

Four ways to rank passages for a query (an RWTH module text):

- tfidf:     word matching. Each word counts more if it is rare in the catalog
             (TF-IDF = term frequency x inverse document frequency); cosine similarity.
- bm25:      word matching too, but repeated words count less and less and long passages
             are not favoured (the standard BM25 formula, k1 = 1.5, b = 0.75).
- embedding: Gemini turns every passage and the query into a list of 768 numbers that
             stands for its meaning; passages whose numbers point the same way rank high
             (cosine similarity). This can match German to English.
- hybrid:    combines bm25 and embedding with reciprocal rank fusion: a passage gets
             1/(60 + rank) from each list and the sums are ranked.

Results can be filtered by document fields (subject, level) before ranking. Results are
per COURSE: if several passages of one course match, the course appears once (best rank).

The index is saved in data/index/ and reused:
    python -m src.retrieval build                 # passages + word indexes + embeddings
    python -m src.retrieval build --no-embed      # free: only passages and word indexes
    python -m src.retrieval search --rwth rwth/Waerme_und_Stoffuebertragung_I.txt --method hybrid
    python -m src.retrieval search "heat exchangers" --method bm25 --subject MEAM,CBE --max-level 4000
"""

import argparse
import hashlib
import json
import math
import pickle
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

from .catalog import INDEX_DIR, PASSAGES_FILE, build_passages, load_passages
from .trace import record_span

EMBED_MODEL = "gemini-embedding-001"
EMBED_DIMS = 768
EMBED_BATCH = 100
EMBED_PRICE_USD_PER_MILLION = 0.15  # paid tier, standard; pricing page checked 2026-11-29
MAX_QUERY_CHARS = 6000  # the embedding model reads at most 2048 tokens
WORD_INDEX_FILE = INDEX_DIR / "word_index.pkl"
EMBED_FILE = INDEX_DIR / "embeddings.npy"
EMBED_META = INDEX_DIR / "embeddings.json"
PARTIAL_FILE = INDEX_DIR / "embeddings_partial.npy"
PARTIAL_META = INDEX_DIR / "embeddings_partial.json"
TEXTS_PER_MINUTE = 2400  # the account allows 3,000 embedded texts per minute; stay below it
METHODS = ("tfidf", "bm25", "embedding", "hybrid")
RRF_K = 60
BM25_K1, BM25_B = 1.5, 0.75

STOPWORDS = set("""a an and are as at be by for from has have in into is it its of on or that the this to was
were will with which their they these those can course courses students student topics include including
also offered prerequisite prerequisites unit units fall spring semester permission instructor
der die das und oder ein eine einer eines zu zur zum im in den dem des mit von für auf als sind ist
werden wird können kann sowie bzw sie es studierenden die""".split())


def tokenize(text: str) -> list[str]:
    # NFKC turns PDF ligatures like "ﬁ" back into "fi", so "ﬁnite" matches "finite"
    text = unicodedata.normalize("NFKC", text).lower()
    return [w for w in re.findall(r"[^\W\d_]{2,}", text) if w not in STOPWORDS]


def _fingerprint(passages: list[dict]) -> str:
    return hashlib.sha256("\n".join(p["passage_id"] + p["text"] for p in passages).encode("utf-8")).hexdigest()[:16]


# ---------- word indexes ----------------------------------------------------------------

def build_word_index(passages: list[dict]) -> dict:
    docs = [Counter(tokenize(p["text"])) for p in passages]
    n = len(docs)
    df = Counter(t for d in docs for t in d)
    idf_tfidf = {t: math.log(n / c) + 1.0 for t, c in df.items()}
    idf_bm25 = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
    lengths = [sum(d.values()) for d in docs]
    avg_len = sum(lengths) / n
    tfidf, bm25 = defaultdict(list), defaultdict(list)
    for i, d in enumerate(docs):
        weights = {t: (1 + math.log(c)) * idf_tfidf[t] for t, c in d.items()}
        norm = math.sqrt(sum(w * w for w in weights.values())) or 1.0
        for t, w in weights.items():
            tfidf[t].append((i, w / norm))
        for t, c in d.items():
            bm25[t].append((i, idf_bm25[t] * c * (BM25_K1 + 1) / (c + BM25_K1 * (1 - BM25_B + BM25_B * lengths[i] / avg_len))))
    return {"fingerprint": _fingerprint(passages), "idf_tfidf": idf_tfidf, "tfidf": dict(tfidf), "bm25": dict(bm25)}


def _score_tfidf(index: dict, query: str) -> dict[int, float]:
    q = Counter(t for t in tokenize(query) if t in index["idf_tfidf"])
    weights = {t: (1 + math.log(c)) * index["idf_tfidf"][t] for t, c in q.items()}
    norm = math.sqrt(sum(w * w for w in weights.values())) or 1.0
    scores: dict[int, float] = defaultdict(float)
    for t, w in weights.items():
        for i, dw in index["tfidf"][t]:
            scores[i] += dw * w / norm
    return scores


def _score_bm25(index: dict, query: str) -> dict[int, float]:
    scores: dict[int, float] = defaultdict(float)
    for t in set(tokenize(query)):  # each query word counts once
        for i, s in index["bm25"].get(t, ()):
            scores[i] += s
    return scores


# ---------- embeddings ------------------------------------------------------------------

def _embed(texts: list[str], task: str) -> tuple[np.ndarray, int]:
    """Embed texts with Gemini; returns unit-length vectors and an estimated token count."""
    from google.genai import types

    from .llm import _get_client as get_client

    start = time.perf_counter()
    resp = get_client().models.embed_content(
        model=EMBED_MODEL, contents=texts,
        config=types.EmbedContentConfig(task_type=task, output_dimensionality=EMBED_DIMS))
    vecs = np.array([e.values for e in resp.embeddings], dtype=np.float32)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-12
    tokens = sum(len(t) for t in texts) // 4  # estimate: about 4 characters per token
    record_span(f"tool:embed:{task.lower()}", input={"n_texts": len(texts)}, output=None,
                latency_s=time.perf_counter() - start, error=None, est_tokens=tokens)
    return vecs, tokens


def build_embeddings(passages: list[dict]) -> dict:
    """Embed all passages. Progress is saved after every batch (PARTIAL_FILE), so a stop
    (quota, network) never pays twice: the next build continues where it stopped. The
    speed is kept under the account's limit of 3,000 texts per minute."""
    fp = _fingerprint(passages)
    parts, tokens, done = [], 0, 0
    if PARTIAL_FILE.exists() and PARTIAL_META.exists():
        meta = json.loads(PARTIAL_META.read_text(encoding="utf-8"))
        if meta["fingerprint"] == fp:
            parts, tokens, done = [np.load(PARTIAL_FILE)], meta["est_tokens"], meta["done"]
            print(f"  continuing after {done} passages already embedded")
    start = time.perf_counter()
    for b in range(done, len(passages), EMBED_BATCH):
        batch = [p["text"] for p in passages[b:b + EMBED_BATCH]]
        batch_start = time.perf_counter()
        for attempt in range(6):
            try:
                vecs, t = _embed(batch, "RETRIEVAL_DOCUMENT")
                break
            except Exception as error:
                if attempt == 5:
                    raise
                wait = 65 if "429" in str(error) else 2 ** attempt * 5
                print(f"  batch at {b}: {type(error).__name__}, retrying in {wait} s")
                time.sleep(wait)
        parts.append(vecs)
        tokens += t
        np.save(PARTIAL_FILE, np.vstack(parts))
        PARTIAL_META.write_text(json.dumps({"fingerprint": fp, "done": b + len(batch), "est_tokens": tokens}), encoding="utf-8")
        if (b // EMBED_BATCH) % 20 == 0:
            print(f"  embedded {b + len(batch)}/{len(passages)} passages")
        time.sleep(max(0.0, 60.0 * len(batch) / TEXTS_PER_MINUTE - (time.perf_counter() - batch_start)))
    matrix = np.vstack(parts)
    np.save(EMBED_FILE, matrix)
    meta = {"model": EMBED_MODEL, "dims": EMBED_DIMS, "n": len(passages), "fingerprint": _fingerprint(passages),
            "est_tokens": tokens, "est_cost_usd": round(tokens / 1e6 * EMBED_PRICE_USD_PER_MILLION, 4),
            "seconds": round(time.perf_counter() - start, 1)}
    EMBED_META.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    PARTIAL_FILE.unlink(missing_ok=True)
    PARTIAL_META.unlink(missing_ok=True)
    return meta


# ---------- the searcher ----------------------------------------------------------------

@dataclass
class Hit:
    rank: int
    code: str
    passage_id: str
    score: float
    text: str
    also_offered_as: list


class Searcher:
    """Loads the saved index once and answers many queries."""

    def __init__(self, need_embeddings: bool = True):
        self.passages = load_passages()
        fp = _fingerprint(self.passages)
        with open(WORD_INDEX_FILE, "rb") as f:
            self.words = pickle.load(f)
        if self.words["fingerprint"] != fp:
            raise SystemExit("The word index does not match the passages. Rebuild:  python -m src.retrieval build")
        self.vectors = None
        if need_embeddings:
            if not EMBED_FILE.exists():
                raise SystemExit("No embeddings saved yet. Build them:  python -m src.retrieval build")
            meta = json.loads(EMBED_META.read_text(encoding="utf-8"))
            if meta["fingerprint"] != fp:
                raise SystemExit("The embeddings do not match the passages. Rebuild:  python -m src.retrieval build")
            self.vectors = np.load(EMBED_FILE)
        self.last_query_tokens = 0

    def _allowed(self, subjects, min_level, max_level) -> np.ndarray:
        return np.array([(not subjects or p["subject"] in subjects) and min_level <= p["level"] <= max_level
                         for p in self.passages])

    def search(self, query: str, method: str = "hybrid", k: int = 5, subjects: list[str] | None = None,
               min_level: int = 0, max_level: int = 9000) -> list[Hit]:
        start = time.perf_counter()
        allowed = self._allowed(set(subjects or []), min_level, max_level)
        ranked = self._ranked_passages(query[:MAX_QUERY_CHARS], method, allowed)
        hits, seen = [], set()
        for i, score in ranked:
            p = self.passages[i]
            if p["code"] in seen:
                continue
            seen.add(p["code"])
            hits.append(Hit(len(hits) + 1, p["code"], p["passage_id"], round(float(score), 4), p["text"], p["also_offered_as"]))
            if len(hits) == k:
                break
        record_span(f"tool:search:{method}", input={"query_chars": len(query), "k": k, "subjects": subjects,
                                                    "min_level": min_level, "max_level": max_level},
                    output=[h.code for h in hits], latency_s=time.perf_counter() - start, error=None)
        return hits

    def _ranked_passages(self, query: str, method: str, allowed: np.ndarray) -> list[tuple[int, float]]:
        if method == "tfidf":
            scores = _score_tfidf(self.words, query)
        elif method == "bm25":
            scores = _score_bm25(self.words, query)
        elif method == "embedding":
            return self._embedding_ranking(query, allowed)
        elif method == "hybrid":
            fused: dict[int, float] = defaultdict(float)
            words = sorted(((i, s) for i, s in _score_bm25(self.words, query).items() if allowed[i]), key=lambda x: -x[1])
            for ranking in (words[:200], self._embedding_ranking(query, allowed)[:200]):
                for r, (i, _) in enumerate(ranking, 1):
                    fused[i] += 1.0 / (RRF_K + r)
            return sorted(fused.items(), key=lambda x: -x[1])
        else:
            raise ValueError(f"unknown method {method!r}; use one of {METHODS}")
        return sorted(((i, s) for i, s in scores.items() if allowed[i]), key=lambda x: -x[1])

    def _embedding_ranking(self, query: str, allowed: np.ndarray) -> list[tuple[int, float]]:
        qvec, self.last_query_tokens = _embed([query], "RETRIEVAL_QUERY")
        sims = self.vectors @ qvec[0]
        sims[~allowed] = -np.inf
        order = np.argsort(-sims)[:500]
        return [(int(i), float(sims[i])) for i in order if np.isfinite(sims[i])]


def build(embed: bool = True) -> None:
    passages = build_passages()
    print(f"{len({p['code'] for p in passages})} courses -> {len(passages)} passages")
    start = time.perf_counter()
    with open(WORD_INDEX_FILE, "wb") as f:
        pickle.dump(build_word_index(passages), f)
    print(f"word indexes (tfidf, bm25) saved in {time.perf_counter() - start:.1f} s -> {WORD_INDEX_FILE}")
    if embed:
        words = sum(len(p["text"]) for p in passages) // 4
        print(f"embedding about {words:,} tokens (about ${words / 1e6 * EMBED_PRICE_USD_PER_MILLION:.2f}) ...")
        print(f"embeddings saved: {build_embeddings(passages)}")


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv()
    sys.stdout.reconfigure(errors="replace")  # the Windows terminal cannot show every character
    ap = argparse.ArgumentParser(description="Build or query the Penn catalog search index (F1).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--no-embed", action="store_true", help="skip the (paid) embeddings")
    s = sub.add_parser("search")
    s.add_argument("query", nargs="?", default="")
    s.add_argument("--rwth", help="use an RWTH document from data/documents/ as the query, e.g. rwth/X.txt")
    s.add_argument("--method", choices=METHODS, default="hybrid")
    s.add_argument("--k", type=int, default=5)
    s.add_argument("--subject", default="", help="comma-separated subjects, e.g. MEAM,CBE")
    s.add_argument("--min-level", type=int, default=0)
    s.add_argument("--max-level", type=int, default=9000)
    a = ap.parse_args()
    if a.cmd == "build":
        build(embed=not a.no_embed)
        return 0
    query = a.query
    if a.rwth:
        from .documents import load_document
        query = load_document(a.rwth)
    if not query:
        ap.error("give a query text or --rwth")
    searcher = Searcher(need_embeddings=a.method in ("embedding", "hybrid"))
    subjects = [x.strip().upper() for x in a.subject.split(",") if x.strip()]
    for h in searcher.search(query, a.method, a.k, subjects, a.min_level, a.max_level):
        print(f"{h.rank}. {h.code}  (score {h.score})  {h.text[:140]}...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
