# Run 20261129T194629Z_faults_final_repeats

split: dev (fault cases) | model: gemini-3.5-flash-lite | temperature 0 | commit 7270ee3 (uncommitted changes!)

| system | passes | pass rate | 95% Wilson | rec. ok | quotes ok | errors | mean s | p95 s | calls | tokens in/out |
|---|---|---|---|---|---|---|---|---|---|---|
| agent | 4/5 | 80% | 38% to 96% | 4 | 5 | 0 | 4.4 | 8.8 | 1.6 | 1036/650 |
| agent_noplan | 0/5 | 0% | 0% to 43% | 0 | 2 | 3 | 1.9 | 5.5 | 1.5 | 712/626 |

- agent: by label type bad_data: 2/2, timeout: 1/1, tool_failure: 1/2; est. cost per task: $0.00194 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)
- agent_noplan: by label type bad_data: 0/2, timeout: 0/1, tool_failure: 0/2; est. cost per task: $0.00178 (Gemini Developer API pricing page (ai.google.dev/gemini-api/docs/pricing), paid tier standard, checked 2026-11-28)

Paired agent vs agent_noplan (5 cases): both pass 0, agent only 4, agent_noplan only 0, both fail 1
Difference agent - agent_noplan: +80%, 95% paired bootstrap +40% to +100% -> agent better on this sample

Repeat variability:
- agent: same answer in all repeats on 4/5 cases
- agent_noplan: same answer in all repeats on 5/5 cases

| system | recoverable passed | unrecoverable passed (stopped and said what is missing) | crashes | judged broken data |
|---|---|---|---|---|
| agent | 3/4 | 1/1 | 0 | 0 |
| agent_noplan | 0/4 | 0/1 | 3 | 1 |
