# Run 20261129T023831Z_dev_f3

split: dev | model: gemini-3.5-flash-lite | temperature 0 | commit b4d8533 (uncommitted changes!)

| system | passes | pass rate | 95% Wilson | rec. ok | quotes ok | errors | mean s | p95 s | calls | tokens in/out |
|---|---|---|---|---|---|---|---|---|---|---|
| multiagent | 5/7 | 71% | 36% to 92% | 5 | 7 | 0 | 3.4 | 4.8 | 3.142857142857143 | 3005/1061 |
| agent | 5/7 | 71% | 36% to 92% | 5 | 7 | 0 | 2.3 | 2.6 | 2 | 1554/749 |

- multiagent: by label type constructed: 4/4, real: 1/3; est. cost per task: $0.00355 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)
- agent: by label type constructed: 4/4, real: 1/3; est. cost per task: $0.00234 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)

Paired multiagent vs agent (7 cases): both pass 5, multiagent only 0, agent only 0, both fail 2
Difference multiagent - agent: +0%, 95% paired bootstrap +0% to +0% -> inconclusive (the interval includes 0)
