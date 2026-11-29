# Run 20261129T034309Z_test_final_repeats

split: test | model: gemini-3.5-flash-lite | temperature 0 | commit f90e574 (uncommitted changes!)

| system | passes | pass rate | 95% Wilson | rec. ok | quotes ok | errors | mean s | p95 s | calls | tokens in/out |
|---|---|---|---|---|---|---|---|---|---|---|
| agent | 4/5 | 80% | 38% to 96% | 4 | 5 | 0 | 2.7 | 3.9 | 2 | 1224/880 |
| baseline | 4/5 | 80% | 38% to 96% | 4 | 5 | 0 | 1.0 | 1.2 | 1 | 565/205 |
| multiagent | 4/5 | 80% | 38% to 96% | 4 | 4 | 0 | 3.9 | 5.8 | 3.2 | 2715/1267 |
| agent_before | 4/5 | 80% | 38% to 96% | 4 | 4 | 0 | 2.7 | 3.8 | 2 | 1165/975 |

- agent: by label type constructed: 3/3, real: 1/2; est. cost per task: $0.00257 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)
- baseline: by label type constructed: 3/3, real: 1/2; est. cost per task: $0.00068 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)
- multiagent: by label type constructed: 3/3, real: 1/2; est. cost per task: $0.00398 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)
- agent_before: by label type constructed: 3/3, real: 1/2; est. cost per task: $0.00279 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)

Paired agent vs baseline (5 cases): both pass 4, agent only 0, baseline only 0, both fail 1
Difference agent - baseline: +0%, 95% paired bootstrap +0% to +0% -> inconclusive (the interval includes 0)

Paired multiagent vs agent (5 cases): both pass 4, multiagent only 0, agent only 0, both fail 1
Difference multiagent - agent: +0%, 95% paired bootstrap +0% to +0% -> inconclusive (the interval includes 0)

Paired agent vs agent_before (5 cases): both pass 4, agent only 0, agent_before only 0, both fail 1
Difference agent - agent_before: +0%, 95% paired bootstrap +0% to +0% -> inconclusive (the interval includes 0)

Repeat variability:
- agent: same answer in all repeats on 5/5 cases
- baseline: same answer in all repeats on 5/5 cases
- multiagent: same answer in all repeats on 5/5 cases
- agent_before: same answer in all repeats on 5/5 cases
