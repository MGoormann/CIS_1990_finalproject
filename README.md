# Credit Transfer Advocate & Critic

CIS 1990 final project (solo). An agent that compares a Penn course with an RWTH Aachen module
and recommends **recognize / partial / reject / not_enough_information**, with quotes from both
documents that are checked in code. A second mode finds matching Penn courses for an RWTH module.

Features: F1 retrieval, F3 advocate + critic, F4 planning and error recovery, F7 tracing.

### Which files belong to which feature

| Feature | Files (in `src/`, tests in `tests/`) | Used in |
|---|---|---|
| Core | `pipeline.py` (prompts, quote check, rule), `llm.py` (Gemini), `documents.py` (document tool), `quotes.py`, `baseline.py`, `run_eval.py`, `stats.py`, `pricing.py`, `cases.py`, `run_case.py` | every run |
| **F4** Planning and error recovery | `planner.py` (**the final agent**), `faults.py`, `run_faults.py` · tests: `test_planner.py` | every run of the final agent |
| **F7** Observability | `trace.py`, `traces.py` (+ cost by step via `pricing.py`) · tests: `test_trace.py` | every run (traces) |
| **F3** Multi-agent coordination | `multiagent.py` · tests: `test_multiagent.py` | the `multiagent` system and `run_case.py --multi` |
| **F1** Retrieval | `catalog.py`, `retrieval.py`, `rag.py`, `find_mode.py`, `run_retrieval.py`, `handbook.py` (+ `pdftools.py`) · tests: `test_retrieval.py`, `test_find_mode.py` | the find-matches mode and the F1 evaluation |

Every file also names its feature in its first line.
Model: `gemini-3.5-flash-lite` (Gemini Developer API), temperature 0.

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env          # then put your own Gemini key into .env (never commit it)
```

Reading PDFs (catalog, handbook) needs `pdftotext` (poppler) on the PATH; the agent and the
evaluation work without it.

## Run the agent (one command)

Easiest: a numbered menu with every option (credit check, advocate + critic, find mode, catalog
search, the last trace, saved results, module list, offline tests). It shows the command behind
each option before running it.

```bash
python menu.py
```

Or the direct command:

```bash
python run_case.py case01            # the final agent on one case from eval/cases.csv
python run_case.py case01 --multi    # the advocate + critic variant (F3)
```

Any other pair (for example an input chosen in the demo):

```bash
python run_case.py --penn-code "MEAM 2030" --rwth-module "Thermodynamics I/II"
python run_case.py --penn-code "MEAM 2030" --rwth-doc rwth/Waerme_und_Stoffuebertragung_I.txt
python run_case.py --penn-file syllabus.pdf --rwth-file module.txt --expected partial
python -m src.handbook --list        # all module titles in the WiMB handbook
```

`--penn-code` needs the saved catalog passages (`data/index/`, see F1 below); `--rwth-module`
needs the WiMB handbook modules, saved once from the PDF in `data/raw_sources/rwth_handbook/`
with `python -m src.handbook --build-cache`. PDFs are read with `pdftotext` (poppler), found on
the PATH or in the Git for Windows folder.

Prints the plan, every outcome with its verdict and checked quotes, the recommendation, whether
it matches the expected answer, and the path of the trace it wrote.

Find matching Penn courses for an RWTH module (needs the search index, see F1 below):

```bash
python -m src.find_mode --rwth rwth/Waerme_und_Stoffuebertragung_I.txt
```

## Run the evaluation (one command)

```bash
python -m src.run_eval
```

Runs the final agent and the baseline on all dev cases and saves per-case results, traces and a
summary to `results/<run id>/`. Options:

- `--split test --confirm-test` - the held-out test run (only after the design freeze)
- `--systems agent,baseline,multiagent,agent_before --pairs agent:baseline,multiagent:agent`
- `--cases case01,case02` - only some cases; `--repeats 3` - the repeat sample
- `--fake` - offline dry run with fake systems (no API calls)

The exact commands of the final test run are in `eval/freeze.md`.

Other evaluations:

```bash
python -m src.run_faults        # F4: 15 fault cases, planning agent vs agent without a plan
python -m src.run_retrieval     # F1: 20 retrieval questions (needs the search index)
python -m src.traces results/<run id> --breakdown      # F7: cost and time per step type
python -m src.traces results/<run id> --case case24 --system agent --show
python -m src.cases             # check the case table
python -m unittest discover tests                      # offline tests, no API calls
```

## Search index for F1 (optional)

Put the Penn catalog PDF in `data/raw_sources/penn_catalog/2026-2027-all.pdf` (not in git), then
`python -m src.retrieval build` (passages, word indexes and embeddings; about $0.40 once). The
index is saved in `data/index/` (not in git). Search directly with
`python -m src.retrieval search --rwth rwth/X.txt --method hybrid` (methods: tfidf, bm25,
embedding, hybrid; filters: `--subject MEAM,CBE`, `--max-level 4000`).

## Results

| Evidence | Folder |
|---|---|
| Final test run (frozen commit, tag `freeze-final`) | `results/20261129T033845Z_test_final/` |
| Its repeat sample | `results/20261129T034309Z_test_final_repeats/` |
| F4 fault cases on the frozen agent | `results/20261129T194412Z_faults_final/` (+ `_faults_final_repeats`) |
| F1 retrieval and find-matches mode | `results/20261129T193636Z_retrieval/` |
| Dev runs and design changes | `results/*_dev_*`, `eval/dev_changes.md` |

## Layout

- `run_case.py` - run the agent on one case
- `src/planner.py` - the final agent (plan, retries, replanning, document checks; F4)
- `src/pipeline.py` - extraction, judge, quote check, recommendation rule
- `src/multiagent.py` - advocate, critic and controller (F3)
- `src/retrieval.py`, `src/catalog.py`, `src/rag.py`, `src/find_mode.py` - search and find mode (F1)
- `src/trace.py`, `src/traces.py` - tracing and the trace search script (F7)
- `src/faults.py`, `src/run_faults.py` - fault injection and the fault runner (F4)
- `src/baseline.py` - the baseline (one model call with both documents, quotes checked)
- `src/run_eval.py`, `src/stats.py`, `src/pricing.py` - runner, statistics, prices
- `eval/` - cases, labels rule (`LABELS.md`), freeze record, fault cases, retrieval questions, change log
- `data/documents/` - dated copies of course documents, sources in `data/documents/SOURCES.md`
- `results/` - one folder per run: `config.json`, `results.jsonl`, `traces.jsonl`, `summary.md`
- `tests/` - offline tests (no API calls)

## Notes

- No credentials are committed. The key lives only in `.env`, which is git-ignored.
- Raw experience reports, the Penn catalog, the RWTH handbooks and the search index stay local
  (`data/raw_reports/`, `data/raw_sources/`, `data/index/`, all git-ignored).
- Dependencies are pinned in `requirements.txt`.
