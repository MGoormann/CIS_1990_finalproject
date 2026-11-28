# Run 20261128T222027Z_dev_primary

split: dev | model: gemini-3.5-flash-lite | temperature 0 | commit 58380b3

| system | passes | pass rate | 95% Wilson | rec. ok | quotes ok | errors | mean s | p95 s | calls | tokens in/out |
|---|---|---|---|---|---|---|---|---|---|---|
| agent | 5/7 | 71% | 36% to 92% | 5 | 7 | 0 | 2.6 | 3.1 | 2 | 1544/776 |
| baseline | 5/7 | 71% | 36% to 92% | 5 | 7 | 0 | 1.0 | 1.2 | 1 | 745/215 |

- agent: by label type real: 1/3, constructed: 4/4; est. cost per task: unavailable (no price entered)
- baseline: by label type real: 1/3, constructed: 4/4; est. cost per task: unavailable (no price entered)

Paired (7 cases): both pass 5, agent only 0, baseline only 0, both fail 2
Difference agent - baseline: +0%, 95% paired bootstrap +0% to +0% -> inconclusive (the interval includes 0)
