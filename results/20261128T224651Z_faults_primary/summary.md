# Run 20261128T224651Z_faults_primary

split: dev (fault cases) | model: gemini-3.5-flash-lite | temperature 0 | commit 5ebfe18 (uncommitted changes!)

| system | passes | pass rate | 95% Wilson | rec. ok | quotes ok | errors | mean s | p95 s | calls | tokens in/out |
|---|---|---|---|---|---|---|---|---|---|---|
| agent | 15/15 | 100% | 80% to 100% | 15 | 15 | 0 | 6.7 | 16.3 | 1.4666666666666666 | 1047/581 |
| agent_noplan | 1/15 | 7% | 1% to 30% | 2 | 5 | 9 | 2.6 | 6.2 | 1.5 | 1189/580 |

- agent: by label type bad_data: 5/5, timeout: 5/5, tool_failure: 5/5; est. cost per task: $0.00177 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)
- agent_noplan: by label type bad_data: 0/5, timeout: 1/5, tool_failure: 0/5; est. cost per task: $0.00181 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)

Paired agent vs agent_noplan (15 cases): both pass 1, agent only 14, agent_noplan only 0, both fail 0
Difference agent - agent_noplan: +93%, 95% paired bootstrap +80% to +100% -> agent better on this sample

| system | recoverable passed | unrecoverable passed (stopped and said what is missing) | crashes | judged broken data |
|---|---|---|---|---|
| agent | 10/10 | 5/5 | 0 | 0 |
| agent_noplan | 1/10 | 0/5 | 9 | 3 |
