# Run 20261129T194412Z_faults_final

split: dev (fault cases) | model: gemini-3.5-flash-lite | temperature 0 | commit 7270ee3

| system | passes | pass rate | 95% Wilson | rec. ok | quotes ok | errors | mean s | p95 s | calls | tokens in/out |
|---|---|---|---|---|---|---|---|---|---|---|
| agent | 13/15 | 87% | 62% to 96% | 13 | 15 | 0 | 6.6 | 16.3 | 1.4666666666666666 | 1069/551 |
| agent_noplan | 1/15 | 7% | 1% to 30% | 1 | 6 | 9 | 2.5 | 6.4 | 1.3333333333333333 | 950/438 |

- agent: by label type bad_data: 4/5, timeout: 5/5, tool_failure: 4/5; est. cost per task: $0.00170 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)
- agent_noplan: by label type bad_data: 0/5, timeout: 1/5, tool_failure: 0/5; est. cost per task: $0.00138 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)

Paired agent vs agent_noplan (15 cases): both pass 1, agent only 12, agent_noplan only 0, both fail 2
Difference agent - agent_noplan: +80%, 95% paired bootstrap +60% to +100% -> agent better on this sample

| system | recoverable passed | unrecoverable passed (stopped and said what is missing) | crashes | judged broken data |
|---|---|---|---|---|
| agent | 8/10 | 5/5 | 0 | 0 |
| agent_noplan | 1/10 | 0/5 | 9 | 2 |
