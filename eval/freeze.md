# Design freeze for the final test run (handout Section 4.2)

Frozen on 2026-11-29. The frozen state is the git commit with the tag **`freeze-final`**
(this file is part of that commit). After the freeze, code, prompts, grading rules and labels
are not changed before or after the test run. Anything that looks wrong in the test results is
explained in the write-up, not fixed.

## How often the test cases were used before the freeze

Never. No system has been run on a test case: every run in `results/` before the freeze is on
the dev split, on fault cases built on dev cases (F4), or on the retrieval questions (F1, from
modules that no test case uses). Test labels were last changed on 2026-11-29 before any test
run (see `eval/LABELS.md`).

## What is frozen

| Item | Value |
|---|---|
| Model | `gemini-3.5-flash-lite` (Gemini Developer API, paid tier), temperature 0 |
| Libraries | Python 3.14.5, google-genai 3.0.0, pydantic 2.14.3, numpy 2.5.5 |
| Request timeout | 90 s per model call |
| Final agent | `agent` = planning agent (`src/planner.py`, F4) with the compact judge (`JUDGE_STYLE = "compact"`, F7 fix) |
| Retry policy | planning agent: retries with waits 1, 2, 4 s, then replanning; other systems: 1 retry per model call after 5 s |
| Grading | pass = recommendation equals the label AND every quote is in its source (case-insensitive, whitespace and typography normalized), graded in code (`src/run_eval.py`, `src/quotes.py`) |
| Recommendation rule | points full 1, partial 0.5, none/unverified 0; recognize if average >= 0.75 and no outcome uncovered; reject if average < 0.25; otherwise partial; not_enough_information if no outcomes or more than half unverified (`src/pipeline.py`) |
| Labels | `eval/cases.csv`, rule in `eval/LABELS.md`; test split: 25 cases (10 recognize, 11 reject, 4 partial; 5 real, 20 constructed) |
| Statistics | Wilson 95% intervals; paired counts; paired bootstrap, 10,000 resamples, seed 0 |

## Systems and comparisons in the final run

| System | Role |
|---|---|
| `agent` | the final agent (core result) |
| `baseline` | one model call with both documents and quote checking (core comparison) |
| `multiagent` | advocate + critic + code controller, max 2 rounds (F3) |
| `agent_before` | the final agent with the judge before the F7 fix (`judge_style="full"`) (F7 before/after) |

Paired comparisons: `agent` vs `baseline` (core), `multiagent` vs `agent` (F3: compared with
one agent that has all the tools), `agent` vs `agent_before` (F7: before and after, with quality).

## Repeat cases, chosen before the run

case08 (real, recognize), case09 (real, reject), case13 (constructed, reject),
case23 (constructed, recognize), case31 (constructed, partial).
Each runs 3 times per system in a separate run. The repeats are reported separately and are
not part of the primary pass rates. (The plan named case26; it was replaced by case23 because
case26 became a partial case when its label changed, and a constructed recognize case was
needed for the mix.)

## Commands (run once each)

```bash
python -m src.run_eval --split test --confirm-test --systems agent,baseline,multiagent,agent_before --pairs agent:baseline,multiagent:agent,agent:agent_before --label final
python -m src.run_eval --split test --confirm-test --systems agent,baseline,multiagent,agent_before --pairs agent:baseline,multiagent:agent,agent:agent_before --cases case08,case09,case13,case23,case31 --repeats 3 --label final_repeats
```

A run that stops early (network, quota) may be restarted once; that is reported. Errors inside a
case are recorded as failures, not rerun.
