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

Status: both changes are tested offline (`tests/test_quotes_and_rule.py`); a new dev run
is still needed to see their effect.
