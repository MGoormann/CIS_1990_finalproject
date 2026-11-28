# Run 20261128T215552Z_dev_primary

split: dev | model: gemini-3.5-flash-lite | temperature 0 | commit b2fabb1 (uncommitted changes!)

| system | passes | pass rate | 95% Wilson | rec. ok | quotes ok | errors | mean s | p95 s | calls | tokens in/out |
|---|---|---|---|---|---|---|---|---|---|---|
| agent | 2/7 | 29% | 8% to 64% | 3 | 5 | 1 | 4.4 | 10.1 | 2 | 1373/631 |
| baseline | 4/7 | 57% | 25% to 84% | 4 | 6 | 1 | 1.6 | 3.9 | 1 | 717/214 |

- agent: by label type real: 0/3, constructed: 2/4; est. cost per task: unavailable (no price entered)
- baseline: by label type real: 1/3, constructed: 3/4; est. cost per task: unavailable (no price entered)

Paired (7 cases): both pass 2, agent only 0, baseline only 2, both fail 3
Difference agent - baseline: -29%, 95% paired bootstrap -71% to +0% -> inconclusive (the interval includes 0)
