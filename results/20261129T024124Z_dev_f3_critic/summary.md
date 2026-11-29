# Run 20261129T024124Z_dev_f3_critic

split: dev | model: gemini-3.5-flash-lite | temperature 0 | commit b4d8533 (uncommitted changes!)

| system | passes | pass rate | 95% Wilson | rec. ok | quotes ok | errors | mean s | p95 s | calls | tokens in/out |
|---|---|---|---|---|---|---|---|---|---|---|
| multiagent | 5/7 | 71% | 36% to 92% | 5 | 7 | 0 | 3.4 | 4.7 | 3.142857142857143 | 3130/1052 |
| agent | 4/7 | 57% | 25% to 84% | 4 | 7 | 0 | 2.3 | 2.9 | 2 | 1554/778 |

- multiagent: by label type constructed: 4/4, real: 1/3; est. cost per task: $0.00357 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)
- agent: by label type constructed: 4/4, real: 0/3; est. cost per task: $0.00241 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)

Paired multiagent vs agent (7 cases): both pass 4, multiagent only 1, agent only 0, both fail 2
Difference multiagent - agent: +14%, 95% paired bootstrap +0% to +43% -> inconclusive (the interval includes 0)
