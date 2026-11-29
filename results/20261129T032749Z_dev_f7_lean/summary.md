# Run 20261129T032749Z_dev_f7_lean

split: dev | model: gemini-3.5-flash-lite | temperature 0 | commit 99d77d7 (uncommitted changes!)

| system | passes | pass rate | 95% Wilson | rec. ok | quotes ok | errors | mean s | p95 s | calls | tokens in/out |
|---|---|---|---|---|---|---|---|---|---|---|
| agent | 5/7 | 71% | 36% to 92% | 5 | 7 | 0 | 2.1 | 2.7 | 2 | 1551/545 |
| agent_before | 5/7 | 71% | 36% to 92% | 5 | 7 | 0 | 2.5 | 3.1 | 2 | 1554/787 |

- agent: by label type constructed: 4/4, real: 1/3; est. cost per task: $0.00183 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)
- agent_before: by label type constructed: 4/4, real: 1/3; est. cost per task: $0.00243 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)

Paired agent vs agent_before (7 cases): both pass 5, agent only 0, agent_before only 0, both fail 2
Difference agent - agent_before: +0%, 95% paired bootstrap +0% to +0% -> inconclusive (the interval includes 0)

Repeat variability:
- agent: same answer in all repeats on 6/7 cases
- agent_before: same answer in all repeats on 6/7 cases
