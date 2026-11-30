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

## 2026-11-29: F3 critic made stricter (one planned try, written down before the run)

- Problem seen on dev run `results/20261129T023831Z_dev_f3`: the critic accepted the
  advocate's claim on 13 of 14 board rows across the 7 dev cases, so advocate + critic
  answered exactly like the single planning agent (5/7 each) at about 1.5x the cost.
- Change (`src/multiagent.py`, `CRITIC_ROLE`): a general checklist instead of a free review.
  Accept 'full' only if (1) EVERY part of the outcome (each method, skill, application named)
  is shown in a Penn quote, (2) the Penn text teaches it at a comparable depth, not just
  names the area, and (3) the quote is about this outcome, not a neighbouring topic. Also
  object when a claim is too LOW (the evidence supports more).
- Rule for this try: one change only, judged on the dev run that follows; if it does not
  help, it is reverted or kept for honest reasons stated here, and not tuned further.
  The test cases are not looked at.

### Effect, checked on dev run `results/20261129T024124Z_dev_f3_critic`

- Advocate + critic 5/7, planning agent 4/7 (the planning agent was not changed; it lost
  case01 this time by giving partial: run-to-run variation, as seen before).
- The stricter critic still objected on only 1 of 38 board rows (case01, outcome raised from
  partial to full, which the advocate accepted). On case02 and case03 it accepted every claim
  again, so the change did not fix the case it was aimed at.
- Decision: the change is kept (it is general, nothing got worse) and the critic is NOT tuned
  further. The +14% difference on dev is inconclusive (bootstrap +0% to +43%) and mostly comes
  from the planning agent's own variation on case01. The real comparison is the frozen run on
  the 25 test cases.

## 2026-11-29: F7 bottleneck fix - shorter judge answer (planned before the run)

- Bottleneck found with the traces (`python -m src.traces results/20261129T024124Z_dev_f3_critic
  --system agent --breakdown`): the judge step (`llm:judge_outcomes`) takes 74% of the
  planning agent's cost and about two thirds of its model time (1.47 s mean vs 0.78 s for the
  extraction). It writes about 600 output tokens per call, and output tokens cost about 8x
  more than input tokens ($2.50 vs $0.30 per 1M). No thinking tokens are used.
- Change (`src/pipeline.py`, `judge_outcomes(style="compact")`): the judge is told to give a
  reasoning of at most one sentence (about 25 words) and at most 2 quotes per side, each short.
  Quotes stay required, so the quote check and the recommendation rule are unchanged.
  The old prompt stays available as `style="full"`; the runner system `agent_before` uses it,
  so F7 can compare before and after on the test set.
- Rule: checked on dev only. The fix is kept only if dev quality (pass count, valid quotes) is
  not worse; otherwise it is dropped and F7 reports that.

### Effect, checked on dev run `results/20261129T032350Z_dev_f7_check` (7 cases x 3 runs each)

- Quality is the same: 13/21 passing runs for both versions, all quotes real in 21/21 runs
  for both; primary runs 4/7 for both (the same 4 cases), same answer in all 3 repeats on 6/7
  cases for both.
- The gain is small: judge answer tokens 561 vs 607 on average (-8%), judge time 1.53 s vs
  1.65 s (-7%), whole-task cost $0.00232 vs $0.00239 (-3%).
- Why so small (seen in the traces): the judge still copies the whole RWTH sentence as its
  RWTH quote, which repeats the outcome text the extraction step already copied word for word,
  and the JSON structure itself costs tokens. The reasoning was already about one sentence.
- Decision: the fix is kept (quality is not worse). Whether to try a second, stronger fix on
  dev is left to the student.

## 2026-11-29: F7 bottleneck fix, second try - judge no longer repeats the RWTH sentence (planned before the run)

- Chosen by the student after the small effect of the first try.
- Change (`src/pipeline.py`, `judge_outcomes(style="lean")`, now the final agent's style):
  the judge returns only verdict, Penn quotes and a one-sentence reasoning per outcome (plus
  the short-answer rule of the first try). It no longer returns RWTH quotes. Instead, the
  extracted outcome itself is used as the RWTH evidence: it was copied word for word by the
  extraction step and is checked against the RWTH text in code.
- Grading consequence (so "all quotes are real" keeps its meaning): an outcome that is NOT
  word for word in the RWTH text gets the verdict "unverified" (0 points) instead of only a
  note. Before, such an outcome only produced a note.
- Rule: dev only, 7 cases x 3 runs, compared with `agent_before` (the full judge). Kept only
  if dev quality (passing runs, valid quotes) is not worse; otherwise the first, small fix
  stays the final one.

### Effect, checked on dev run `results/20261129T032749Z_dev_f7_lean` (7 cases x 3 runs each)

- Much cheaper: judge answer tokens 355 vs 642 (-45%), judge time 1.17 s vs 1.68 s (-30%),
  cost per task $0.00183 vs $0.00243 (-25%), task time 2.0 s vs 2.5 s (-21%).
- But quality was slightly worse: 12/21 passing runs vs 14/21 for `agent_before`; quotes real
  in 20/21 runs vs 21/21. Primary runs were equal (5/7 each, the same cases).
  - case01 (an unstable case: the extraction gives 5 to 12 outcomes): failed 2 of 3 runs with
    the lean judge vs 1 of 3 before. With 3 runs this cannot be told apart from chance.
  - case06 run 1: the answer was right (reject), but one Penn quote was shortened into words
    that are not in the source ("applications for engineering problems" instead of
    "applications of correlations for engineering problems"), so the run fails. The instruction
    to give "a short exact phrase" seems to invite shortened quotes.
  - One outcome was "unverified" under the new stricter RWTH-evidence rule (case06 run 1).
- Decision, by the rule written before the run ("kept only if dev quality is not worse"): the
  lean judge is NOT used. The final agent keeps the first, small fix (style="compact");
  the lean style stays in the code, documented, but unused. No further F7 tries.

## 2026-11-29 (after the final test run): "find matches" mode of the agent (F1 inside the agent)

- Why: the handout says runtime features must be used in the final agent evaluation. The
  frozen credit-transfer agent gets both documents, so it has nothing to search; retrieval
  was evaluated on its own. This adds a second mode of the SAME agent for the student's real
  use case (RWTH module -> matching Penn courses). It is NOT motivated by the test results,
  and it does not change the frozen credit-transfer agent, its prompts or its test results
  (commit `freeze-final`).
- How it works (`src/find_mode.py`): plan first (F4 planner) -> search the catalog for the top
  5 Penn courses (hybrid, the setting chosen before the first F1 run; not switched to the
  embedding search that scored better, because that choice would be tuned on the same 20
  questions) -> extract the RWTH outcomes once -> judge every candidate with the frozen
  judge (compact) and the frozen quote check and rule -> answer with the best candidate
  (recognize before partial before reject; ties: more points, then better search rank).
  If no candidate reaches partial, the answer is "no match".
- Evaluation: the 20 checked retrieval questions plus the 2 boundary queries, in one run
  together with the two earlier F1 setups (one model call with / without retrieval), so all
  three are compared on the same questions in the same run.

### Result, run `results/20261129T193636Z_retrieval` (20 questions + 2 boundary, all setups in one run)

- Find-matches mode 5/20 first answers right (any of 3 right: 9/20) vs 10/20 for one model call
  with retrieval and 4/20 without retrieval (both reproduced the earlier run exactly).
  Mode vs one call with retrieval: -25%, 95% paired bootstrap -45% to -5%: the one call is
  better. Mode vs no retrieval: +5%, inconclusive. Cost $0.0128 vs $0.0011 per question
  (6 model calls), 10.8 s vs 1.2 s.
- Why (per-candidate verdicts in results.jsonl): the frozen credit-transfer judge is strict,
  as on the test set. It almost never gives "recognize" to a whole RWTH module, so most
  candidates end as "partial" (or "reject"), and among several "partial" candidates the
  ranking (points, then search rank) often puts a neighbouring course first (R01, R02, R03,
  R06, R07: the right course was a "partial" candidate but not ranked first). In 7 questions
  no candidate reached "partial" ("no match"), e.g. R10, where MEAM 2110 was judged "reject".
  Some candidates had invented quotes (R05, R19, R20).
- Decision: reported as it is. The mode is not tuned on these 20 questions, because they are
  its evaluation set. Ideas for next steps go into the write-up (rank candidates jointly in one
  comparison call, or by points per outcome).

## 2026-11-30: live inputs for the demo (input handling only)

- Why: in the demo the staff choose the input for a live run. Before, `run_case.py` only took a
  case_id from `eval/cases.csv`.
- Change: `run_case.py` also takes any pair: `--penn-code` (course text from the saved Penn
  catalog passages), `--rwth-module` (module from the WiMB handbook, matched by title, via
  `src/handbook.py find_module`), `--penn-doc/--rwth-doc` (documents in data/documents/) or
  `--penn-file/--rwth-file` (any file). Fetched texts are saved as dated snapshots in
  `data/documents/live/` (git-ignored) and loaded through the normal document tool.
- Not changed: the agent, its prompts, the judge, the quote check and the rule (no diff to
  `freeze-final` in src/pipeline.py, planner.py, multiagent.py, quotes.py, documents.py, llm.py).
  No evaluation was rerun; all reported results stay valid.
- Tried on three new pairs (not in any case set): MEAM 2030 vs Thermodynamics I/II -> partial,
  ECON 0100 vs Introduction to Economics -> partial, MKTG 1010 vs Mechanics I -> reject.
- Fix (same day): in a normal PowerShell, `pdftotext` was not on the PATH (it is installed only
  with Git for Windows), so `--rwth-module` crashed. Now `src/pdftools.py` finds pdftotext on the
  PATH or in the Git for Windows folder, all 95 WiMB handbook modules are saved once in
  `data/index/rwth_wimb_modules.json` (git-ignored; `python -m src.handbook --build-cache`), and
  a PDF given with `--penn-file/--rwth-file` is converted in run_case.py. The agent's document
  loader is unchanged. Checked in PowerShell with Git removed from the PATH.
- Note from the trials: the same pair (MEAM 2030 vs Thermodynamics I/II) answered partial in
  one run and recognize in another: run-to-run variation at temperature 0, as seen on dev.
