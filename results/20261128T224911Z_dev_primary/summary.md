# Run 20261128T224911Z_dev_primary

split: dev | model: gemini-3.5-flash-lite | temperature 0 | commit 5ebfe18 (uncommitted changes!)

| system | passes | pass rate | 95% Wilson | rec. ok | quotes ok | errors | mean s | p95 s | calls | tokens in/out |
|---|---|---|---|---|---|---|---|---|---|---|
| agent | 5/7 | 71% | 36% to 92% | 5 | 7 | 0 | 2.5 | 3.1 | 2 | 1554/746 |
| baseline | 5/7 | 71% | 36% to 92% | 5 | 7 | 0 | 1.0 | 1.1 | 1 | 745/236 |

- agent: by label type constructed: 4/4, real: 1/3; est. cost per task: $0.00233 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)
- baseline: by label type constructed: 4/4, real: 1/3; est. cost per task: $0.00081 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)

Paired agent vs baseline (7 cases): both pass 5, agent only 0, baseline only 0, both fail 2
Difference agent - baseline: +0%, 95% paired bootstrap +0% to +0% -> inconclusive (the interval includes 0)
