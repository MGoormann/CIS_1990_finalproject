# Run 20261129T033845Z_test_final

split: test | model: gemini-3.5-flash-lite | temperature 0 | commit f90e574

| system | passes | pass rate | 95% Wilson | rec. ok | quotes ok | errors | mean s | p95 s | calls | tokens in/out |
|---|---|---|---|---|---|---|---|---|---|---|
| agent | 17/25 | 68% | 48% to 83% | 17 | 25 | 0 | 2.6 | 3.9 | 2 | 1491/839 |
| baseline | 17/25 | 68% | 48% to 83% | 18 | 23 | 0 | 1.0 | 1.4 | 1 | 681/245 |
| multiagent | 16/25 | 64% | 45% to 80% | 18 | 22 | 0 | 3.8 | 6.0 | 3.2 | 3107/1211 |
| agent_before | 17/25 | 68% | 48% to 83% | 17 | 24 | 0 | 2.7 | 3.8 | 2 | 1440/895 |

- agent: by label type constructed: 16/20, real: 1/5; est. cost per task: $0.00254 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)
- baseline: by label type constructed: 16/20, real: 1/5; est. cost per task: $0.00082 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)
- multiagent: by label type constructed: 14/20, real: 2/5; est. cost per task: $0.00396 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)
- agent_before: by label type constructed: 15/20, real: 2/5; est. cost per task: $0.00267 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)

Paired agent vs baseline (25 cases): both pass 16, agent only 1, baseline only 1, both fail 7
Difference agent - baseline: +0%, 95% paired bootstrap -12% to +12% -> inconclusive (the interval includes 0)

Paired multiagent vs agent (25 cases): both pass 15, multiagent only 1, agent only 2, both fail 7
Difference multiagent - agent: -4%, 95% paired bootstrap -16% to +8% -> inconclusive (the interval includes 0)

Paired agent vs agent_before (25 cases): both pass 16, agent only 1, agent_before only 1, both fail 7
Difference agent - agent_before: +0%, 95% paired bootstrap -12% to +12% -> inconclusive (the interval includes 0)
