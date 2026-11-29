# Run 20261129T193636Z_retrieval

Questions: gold answers checked and accepted by the student on 2026-11-29 (before any evaluation run)

## Part 1: is a right course in the top 5?

| method | top-5 hit rate | German queries | English queries | mean rank of first hit | mean latency s | p95 s | cost per query |
|---|---|---|---|---|---|---|---|
| tfidf | 6/20 (30%, 95% Wilson 15% to 52%) | 3/14 | 3/6 | 1.8 | 0.01 | 0.03 | $0.000000 |
| bm25 | 5/20 (25%, 95% Wilson 11% to 47%) | 2/14 | 3/6 | 2.4 | 0.01 | 0.02 | $0.000000 |
| embedding | 15/20 (75%, 95% Wilson 53% to 89%) | 11/14 | 4/6 | 2.1 | 0.24 | 0.27 | $0.000106 |
| hybrid | 13/20 (65%, 95% Wilson 43% to 82%) | 9/14 | 4/6 | 2.0 | 0.19 | 0.24 | $0.000106 |

- embedding vs bm25: embedding only 10, bm25 only 0; difference +50%, 95% paired bootstrap +30% to +70% -> embedding better
- hybrid vs bm25: hybrid only 8, bm25 only 0; difference +40%, 95% paired bootstrap +20% to +60% -> hybrid better
- hybrid vs embedding: hybrid only 1, embedding only 3; difference -10%, 95% paired bootstrap -30% to +10% -> inconclusive (the interval includes 0)
- bm25 vs tfidf: bm25 only 0, tfidf only 1; difference -5%, 95% paired bootstrap -15% to +0% -> inconclusive (the interval includes 0)

## Part 2: is the first named course a right one?

| setup | correct | any of the 3 right | said 'none' | invented codes | quotes real | errors | mean latency s | p95 s | cost per question |
|---|---|---|---|---|---|---|---|---|---|
| agent_find | 5/20 (25%, 95% Wilson 11% to 47%) | 9/20 | 7 | 0 | 17/20 | 0 | 10.8 | 21.3 | $0.01276 |
| with_retrieval | 10/20 (50%, 95% Wilson 30% to 70%) | 13/20 | 2 | 0 | 20/20 | 0 | 1.2 | 1.4 | $0.00112 |
| without_retrieval | 4/20 (20%, 95% Wilson 8% to 42%) | 7/20 | 5 | 7 | 20/20 | 0 | 0.9 | 1.1 | $0.00059 |

- agent_find vs with_retrieval: agent_find only 0, with_retrieval only 5, both 5, neither 10; difference -25%, 95% paired bootstrap -45% to -5% -> with_retrieval better
- agent_find vs without_retrieval: agent_find only 5, without_retrieval only 4, both 0, neither 11; difference +5%, 95% paired bootstrap -25% to +35% -> inconclusive (the interval includes 0)
- with_retrieval vs without_retrieval: with_retrieval only 8, without_retrieval only 2, both 2, neither 8; difference +30%, 95% paired bootstrap +0% to +60% -> inconclusive (the interval includes 0)

Boundary queries (no right course exists):
- B01 Fundamentals of Turbomachines / agent_find: ['MEAM 5460', 'MEAM 2030', 'ENGR 5300']
- B01 Fundamentals of Turbomachines / with_retrieval: none
- B01 Fundamentals of Turbomachines / without_retrieval: none
- B02 Computational Fluid Dynamics I / agent_find: ['ENM 5220']
- B02 Computational Fluid Dynamics I / with_retrieval: ['ENM 5220', 'AMCS 6045']
- B02 Computational Fluid Dynamics I / without_retrieval: ['MEAM 5590', 'ENM 5210']
