# Analysis material for the write-up

Prepared by Claude from the saved results and traces, as **material**, not as the write-up.
The write-up must be in the student's own words. Every number below has a path to its
evidence, so it can be checked and cited. Paths are relative to the repository root.

Main evidence:
- Final test run (frozen commit, tag `freeze-final`): `results/20261129T033845Z_test_final/`
- Its repeats: `results/20261129T034309Z_test_final_repeats/`
- Freeze record: `eval/freeze.md`; label rule: `eval/LABELS.md`; change log: `eval/dev_changes.md`

How to look at any case: `python -m src.traces results/20261129T033845Z_test_final --case case24 --system agent --show`

---

## 1. Core result (write-up section 3)

| System | Passes (25) | 95% Wilson | Quotes real | Mean s | p95 s | Cost per task |
|---|---|---|---|---|---|---|
| agent (final) | 17 (68%) | 48% to 83% | 25/25 | 2.6 | 3.9 | $0.00254 |
| baseline | 17 (68%) | 48% to 83% | 23/25 | 1.0 | 1.4 | $0.00082 |
| multiagent (F3) | 16 (64%) | 45% to 80% | 22/25 | 3.8 | 6.0 | $0.00396 |
| agent_before (F7) | 17 (68%) | 48% to 83% | 24/25 | 2.7 | 3.8 | $0.00267 |

Paired agent vs baseline: both pass 16, agent only 1 (case29), baseline only 1 (case28), both
fail 7; difference +0%, 95% paired bootstrap -12% to +12% -> inconclusive.
Source: `results/20261129T033845Z_test_final/summary.md`.

Repeats (case08, case09, case13, case23, case31, 3 runs each, chosen before the run): every
system gave the same answer in all 3 runs on all 5 cases. Source:
`results/20261129T034309Z_test_final_repeats/summary.md`.

**Results by label (agent):** reject 11/11, partial 4/4, **recognize 2/10**. All four systems
have exactly this shape (recognize 2/10 for each). Real cases: agent 1/5.

The agent's only edge over the baseline is quote honesty: all 25 agent answers had only real
quotes; the baseline had an invented quote in case21 and case22.

## 2. Failure categories (Analysis row: "group failures into named categories")

The agent failed 8 test cases, all labelled recognize: 7 answered partial, 1 answered reject.
Looking at the per-outcome verdicts (`details.outcomes` in `results.jsonl`):

**A. Non-content sentences treated as learning outcomes (4 cases).** The extraction copies
sentences about teaching format or organisation, the judge finds no Penn evidence for them,
and one "none" outcome blocks "recognize" (the rule needs no uncovered outcome).
- case08: "The course consists of a lecture, ... and a tutorial" -> none.
- case28: "Die Teamarbeit wird in Kleingruppenübungen gefördert" -> none (other outcomes full).
- case24: "can discuss questions ... with members of the chair team during consultation hours",
  "apply the methods ... via a web tool (Entscheidungsnavi)" -> none.
- case30: the gripper project and "VDI 2206" development method -> none.

**B. Short Penn catalog text cannot prove detailed RWTH outcomes (5 cases).** The Penn
documents are short catalog descriptions; the judge needs explicit evidence and says
"not explicitly mentioned". Human decision makers also see syllabi or know the field.
- case27: STAT 1110 judged "none" for probability distributions and random variables, which an
  introductory statistics course certainly teaches but its catalog text does not name.
- case10, case21, case22: "partial" for outcomes the Penn text covers only in general words.
- case08: estimation methods and hypothesis tests "not mentioned" in the ECON 2310 text.

**C. Real decisions that accept known gaps (2 cases).** Some real recognitions accepted
differences that the documents show clearly.
- case22: the RWTH module is Python-based and covers data science and AI; the Penn text names
  neither. The real decision was recognize; the agent's "partial" is defensible from the
  documents alone.
- case10: a master-level Penn course (MEAM 5430) recognized for a bachelor module.

**D. Whole-module mismatch in kind (1 case, the reject).** case24 (Decision Theory vs
OIDD 2900): the RWTH outcomes are about personal reflection and a web tool; 12 of 13 outcomes
were "none", so the rule said reject. Every system said reject. This is a label the student may
want to discuss: by the documents alone the overlap is small.

Representative cases to explain (up to 10 allowed): case28 (A, one sentence decides), case27
(B), case22 (C), case24 (D), plus case29 as a success (recognize) and case25 as a correct partial.

**Overall pattern:** the system is systematically too cautious. This is the opposite of the
proposal's risk ("finds a match everywhere"). Cause: an all-outcomes rule (one uncovered
outcome blocks recognize) combined with short catalog descriptions.

## 3. Cost and latency (Analysis row)

Measurement method: latency = wall-clock time per task with `time.perf_counter`, around the
whole system call (document loading, all model calls, retries and waits). Cost = the API's
token counts per call (input; output including thinking) times the list price of
gemini-3.5-flash-lite (paid tier: $0.30 per 1M input, $2.50 per 1M output tokens, pricing page
checked 2026-11-28). Embedding cost for F1: $0.15 per 1M tokens, estimated as characters / 4.
Per-task numbers are in section 1.

Breakdown by step type, final agent on the test set (`python -m src.traces
results/20261129T033845Z_test_final --system agent --breakdown`):

| Step | Calls | Mean s | Share of model time | Cost share |
|---|---|---|---|---|
| llm:extract_outcomes | 25 | 0.86 | 33% | 24% |
| llm:judge_outcomes | 25 | 1.71 | 67% | 76% |
| tool:load_document, check:quotes, plan | 397 | 0.00 | 0% | 0% |

(The "result" row in that table is the whole task, so its time is counted twice there; shares
above are of the model time only.)

---

## 4. F7 Observability: bottleneck before and after (feature page)

- Found on dev with the traces: the judge step took 74% of the cost and about two thirds of
  the model time; it writes about 600 output tokens per call (output costs 8x input).
- Fix 1 (kept, final): short judge answers (`style="compact"`). Fix 2 (no repeated RWTH quote,
  -25% cost on dev) was dropped by the pre-written rule because dev quality was worse (12/21 vs
  14/21 runs, one shortened quote). Both in `eval/dev_changes.md`.
- Test set, before (`agent_before`) vs after (`agent`):

| | Before | After | Change |
|---|---|---|---|
| Passes | 17/25 | 17/25 | paired +0%, bootstrap -12% to +12% |
| Quotes real | 24/25 | 25/25 | |
| Judge output tokens (sum of 25) | 17,991 | 16,443 | -9% |
| Judge mean time | 1.84 s | 1.71 s | -7% |
| Cost per task | $0.00267 | $0.00254 | -5% |
| Mean task time | 2.7 s | 2.6 s | |

  Honest reading: a real but small gain with no quality loss. The bigger possible gain was
  measured and rejected because it hurt quote accuracy.

## 5. F3 Multi-agent: three cases where coordination helped or hurt (feature page)

Overall on test: multiagent 16/25 vs agent 17/25 (multiagent only 1, agent only 2; -4%,
bootstrap -16% to +8%, inconclusive), at 1.6x the cost and 1.5x the time. The critic accepted
162 of 166 advocate claims and objected 4 times.

- **Helped: case21** (Strategic Management, real, recognize). The single agent said partial
  ("lacks explicit evidence of critically discussing theories"). The advocate, whose job is to
  make the strongest honest case, claimed full for all 3 outcomes with real quotes, and the
  critic accepted: recognize, correct. The gain came from the advocate's role, not from the
  critic.
- **Hurt: case23** (Marketing, recognize). The single agent passed. The advocate made one quote
  by joining two pieces of the Penn text ("customer lifetime value, market research"); the
  critic checks content, not wording, and accepted it; the code's quote check then failed the
  case. Coordination added a step that can invent text without adding a check against it.
- **Hurt: case32** (Electrical Engineering, partial). The critic's one objection was right and
  the advocate conceded (outcome 5: full -> partial), and the recommendation was the correct
  "partial". But another advocate quote was not word for word, so the case failed. The critic
  improved a verdict but cannot see quote errors.
- Pattern for the analysis: the critic is built on the same model and agrees almost always,
  so it shares the advocate's blind spots (also seen on dev in case02).

Agent failure tests (Architecture row "test what happens when one agent fails"): offline tests
in `tests/test_multiagent.py` (critic fails -> advocate verdicts kept as "not reviewed";
advocate fails -> not_enough_information; round-2 failure -> objection stands).

## 6. F1 Retrieval (feature page)

Sources: `results/20261129T193636Z_retrieval/summary.md` (latest, all setups in one run) and
`results/20261129T031344Z_retrieval/` (first run; identical numbers).

- Top-5 hit rate on 20 questions: embedding 15/20, hybrid 13/20, tfidf 6/20, bm25 5/20.
  German queries (14): embedding 11, bm25 2. Embedding vs bm25 +50% (bootstrap +30% to +70%).
- Answers: one call with retrieval 10/20, without 4/20 (+30%, bootstrap +0% to +60%,
  inconclusive by the rule); without retrieval the model invented 7 to 8 non-existent course
  codes, with retrieval none.
- The agent's find-matches mode (F1 inside the agent, `src/find_mode.py`): 5/20, worse than one
  call with retrieval (-25%, bootstrap -45% to -5%), at $0.0128 and 10.8 s per question.
  Reason: the strict credit-transfer judge rarely says recognize, so many candidates tie at
  "partial" and the ranking cannot pick the right one; in 7 questions no candidate reached
  partial.
- Three failure categories: (1) language mismatch (word search fails on German queries);
  (2) right topic, wrong level (PHYS 1230 instead of PHYS 0150; graduate ENM 5110 for
  Mathematics II/III); (3) hybrid pulls in word-match noise (Gas Turbines: MEAM 5020 is rank 1
  in embedding search but pushed out of the hybrid top 5 by "MEAM 9999").
- Boundary queries: Turbomachines - one call with retrieval said "none" (good); CFD - every
  setup still named a course.
- Cost/latency per setup: search 0.01 to 0.26 s per query; answers $0.0006 to $0.0128.

## 7. F4 Planning and recovery (feature page)

Rerun on the frozen final agent (same code as `freeze-final`; the first F4 runs used the agent
before the F7 fix): `results/20261129T194412Z_faults_final/` and repeats
`results/20261129T194629Z_faults_final_repeats/`. Fault cases: `eval/fault_cases.json`
(15 cases on dev cases: 5 tool failures, 5 timeouts, 5 bad-data cases).

| | Planning agent (final) | Agent without a plan |
|---|---|---|
| Passes (15) | 13 (87%, Wilson 62% to 96%) | 1 (7%, Wilson 1% to 30%) |
| Recoverable faults | 8/10 | 1/10 |
| Unrecoverable faults (stopped and said what is missing) | 5/5 | 0/5 |
| Crashes | 0 | 9 |
| Answered from broken data | 0 | 2 |

Paired: agent only 12, both 1, both fail 2; +80%, bootstrap +60% to +100% -> agent better.
Repeats (F01, F04, T02, B02, B04 x 3): agent 12/15 runs, agent without a plan 0/15.
First F4 run (agent before the F7 fix, `results/20261128T224651Z_faults_primary/`): 15/15 vs 1/15.

**The 2 failures are not recovery failures.** F04 and B02 are both built on case01 (the dev
case whose extraction varies most). In both, the recovery worked: F04 retried the RWTH load
with waits of 1, 2 and 4 s, then replanned to the backup copy; B02 detected the 404 page and
replanned to the backup copy. The judge then said "partial" instead of "recognize" (one
outcome "none"), the same instability as on dev. In the repeats, T02 run 3 recovered from two
timeouts and answered correctly (reject) but one Penn quote was shortened into words not in the
source ("applications for engineering problems"), the same quote error seen on dev.

Traces to show (recovered and unrecovered):
- Recovered, timeout: `python -m src.traces results/20261129T194412Z_faults_final --case T03 --system agent --show`
  (the one big judge call times out after all retries -> replan into steps 5a and 5b, two
  smaller judge calls -> reject, correct).
- Recovered, bad data: `--case B03` (broken characters detected -> backup copy -> reject, correct).
- Unrecovered, stopped honestly: `--case B04` (wrong course STAT 4700 on both sources -> stops
  before any model call, not_enough_information, names what is missing) and `--case F05`
  (Penn text unavailable from both routes).
- The simple agent for contrast: `--case B04 --system agent_noplan` (judged the wrong course and
  answered reject: right label by luck, counted as a failure because it judged broken data).

Honest limit: the fault cases were designed to exercise the recovery paths that were built;
they show that the recovery works, not how often such faults happen in reality.
