# Hybrid retrieval

v0.2 retrieval is dense only: Chroma + `BAAI/bge-small-en-v1.5`, then a cosine cutoff of 0.80 on `kb.retrieve`. Week 21 adds a second path and keeps the dense path callable as `retrieval_mode=vector`.

## Pipeline

1. Ingest writes Chroma and `storage/chunks.jsonl`. Each chunk id is `{source}#{section_slug}#{index}`.
2. Hybrid retrieve takes top-20 dense hits and top-20 BM25 hits (`rank_bm25`).
3. Reciprocal rank fusion with `k=60` merges the two lists. A 10-question check did not justify a different `k`.
4. `cross-encoder/ms-marco-MiniLM-L-6-v2` reranks the fused top-20 down to top-5.
5. If the best rerank score is below `decline_threshold`, the agent loop returns `insufficient_evidence`.

The cosine cutoff is **not** applied to BM25 or RRF scores. Hybrid decline uses the cross-encoder logit.

## Threshold

`decline_threshold: 0.0` in `configs/rag.yaml`.

On the 50-task golden set:

- Lowest answerable top score: **0.385** (`tool_history_repeat`)
- Highest decline top score: **1.236** (`decline_oem_setpoint`, which names an HSS bearing)

Raising tau above 0.0 would start dropping answerable tool questions before it caught the OEM-setpoint probe. Tau stays 0.0. The OEM miss is recorded in [WHAT_FAILED.md](WHAT_FAILED.md).

## Measured result

See [results/eval_retrieval_v021.md](../results/eval_retrieval_v021.md). Hybrid+rerank beat v0.2 vector on precision@5 (69.3% vs 62.9%) and recall@5 (84.3% vs 75.0%). Citation accuracy was 100% on both, because a top-5 hit on the labelled source counts. Hybrid decline precision was 100% vs 28.1% for the cosine cutoff. Latency p50 rose from 0.063 s to 2.487 s on CPU because of the reranker.

Reproduce:

```powershell
python -m scada_rag.ingest
python -m scada_rag.eval_retrieval --skip-ingest
```
