# Credit Transfer Advocate & Critic

CIS 1990 final project. An agent that compares a Penn course with an RWTH module and
recommends: recognize / partial / reject / not enough information, with quotes from both
documents as evidence.

Status: work in progress (core agent, baseline and evaluation runner work; features are being added).

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt
copy .env.example .env          # then put your own Gemini key into .env
```

## Run the agent

```bash
python run_case.py case01
```

Runs the agent on one case from `eval/cases.csv` and prints the report, the quote checks
and whether the recommendation matches the expected one.

## Run the evaluation

```bash
python -m src.run_eval
```

Runs the agent and the baseline on all dev cases and saves per-case results and a summary
to `results/<run id>/`. Options:

- `--split test --confirm-test` - the held-out test run (only after the design is frozen)
- `--cases case01,case02` - only some cases
- `--repeats 3 --label repeats` - the repeat sample for variability and latency
- `--fake` - offline dry run with fake systems (no API calls)

Check the case table with `python -m src.cases` and run the offline tests with
`python -m unittest discover tests`.

## Layout

- `data/documents/` - dated copies of course documents, sources in `SOURCES.md` (no personal data)
- `eval/cases.csv` - all dev and test cases with expected answers and label sources
- `src/` - agent (`pipeline.py`), baseline (`baseline.py`), runner (`run_eval.py`), statistics (`stats.py`)
- `results/` - one folder per evaluation run: `config.json`, `results.jsonl`, `summary.md`
- `tests/` - offline tests (no API calls)

## Notes

- No credentials are committed. Keys live only in `.env`, which is git-ignored.
- Raw experience reports stay local (`data/raw_reports/`, git-ignored).
