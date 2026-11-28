# Design changes made on dev cases

The handout (Section 4.2, step 1) allows changing code and prompts on dev cases and asks
to state any changes. Test cases are not used for any of these decisions.

## 2026-11-28: recommendation rule and word-for-word quoting

Based on dev run `results/20261128T215552Z_dev_primary` (agent 2/7, baseline 4/7;
case07 failed for both systems because of the free-tier quota, not because of the answer).

1. **Recommendation rule** (`src/pipeline.py`, `decide_recommendation`)
   - Before: "recognize" only if every outcome was judged `full`.
   - Observed: case01 (MEAM 3330 -> Waerme- und Stoffuebertragung I, really recognized)
     had 3 `full` and 1 `partial` outcome and came out `partial`.
   - After: points per outcome (full 1, partial 0.5, none 0); recognize if the average
     is at least 0.75 and no outcome is uncovered; reject below 0.25; partial otherwise.
   - Not changed to fit case03 (ESE 3040 -> Quantitative Methoden, 2 `partial` outcomes):
     lowering the thresholds to pass a single dev case would be fitting the rule to that
     case. case03 stays a known hard case for the failure analysis.

2. **Word-for-word outcomes and RWTH quotes** (`extract_outcomes`, `judge_outcomes`)
   - Before: outcomes were extracted "close to the original wording".
   - Observed: case06 had the right answer (reject) but failed, because the agent quoted
     its own shortened outcomes (e.g. "deep understanding of econometric methods") as if
     they were RWTH text.
   - After: outcomes must be copied word for word; RWTH quotes must come from the RWTH
     document, never from the outcome list. The report now notes how many extracted
     outcomes are not word for word.

Status: both changes are tested offline (`tests/test_quotes_and_rule.py`) and on dev
(see the effect below).

### Effect, checked on dev run `results/20261128T222027Z_dev_primary`

- Agent 5/7 (before: 2/7), baseline 5/7. No errors, all quotes real.
- case01 now passes (recognize); case06 now passes (no invented RWTH quotes); case07 passes
  (it only failed before because of the quota).
- Still failing for both systems: case02 (both say recognize, the real decision was reject;
  the reason for that rejection may not be content) and case03 (both say partial, the real
  decision was recognize).
- Cost at list price (paid tier, $0.30 / $2.50 per 1M input/output tokens, checked
  2026-11-28): agent about $0.0024 per task (1544 input, 776 output tokens), baseline about
  $0.0008 per task (745 input, 215 output tokens). The price was entered after this run
  started, so its summary file still says "unavailable"; later runs include it.

## 2026-11-28: quote check ignores upper/lower case

- Found with the new trace (feature F7): `results/run_case/20261128T222551Z_case01.jsonl`.
  A rerun of case01 judged 5 outcomes (full, partial, full, partial, full). One Penn quote,
  "Applications of correlations for engineering problems.", was rejected only because the
  source has a lower-case "applications". That outcome was downgraded to unverified, so the
  recommendation fell from recognize to partial and the case failed for an invented quote.
- Change (`src/quotes.py`, `quote_in_source`): comparison ignores upper/lower case. All words
  must still match exactly; reworded, shortened or invented quotes still fail (tests in
  `tests/test_quotes_and_rule.py`).
- The same rerun also showed run-to-run variation at temperature 0 (5 outcomes instead of 4),
  which the repeat sample of the final evaluation will measure.
