# Retrieval eval (Week 21)

Golden tasks: 50 from `evals/golden.jsonl`.
v0.2 column is dense Chroma retrieval.
Hybrid is BM25 + vector RRF, then cross-encoder rerank.

| Metric | v0.2 vector | hybrid+rerank |
| --- | --- | --- |
| Context precision@5 | 62.9% | 69.3% |
| Context recall@5 | 75.0% | 84.3% |
| Citation accuracy | 100.0% | 100.0% |
| Decline precision | 28.1% | 100.0% |
| Decline recall | 100.0% | 88.9% |
| Latency p50 (s) | 0.020 | 2.527 |
