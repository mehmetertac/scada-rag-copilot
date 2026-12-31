# What failed

Honest notes from the Week 21 retrieval upgrade. Numbers come from `python -m scada_rag.eval_retrieval`.

## OEM setpoint probe still retrieves the HSS note

`decline_oem_setpoint` asks for a Vestas V90 HSS trip value. The notes refuse to invent OEM setpoints, but they do discuss HSS bearings. The reranker scored the HSS note at **1.236**, above tau 0.0, so hybrid decline missed that row (decline recall 88.9%, 8/9). Raising tau would false-decline answerable tool questions whose top scores sit between 0.38 and 0.78.

## Citation accuracy is source-level

Both columns scored 100% citation accuracy. A hit on the labelled filename counts. Chunk-level citation is stricter and is not the headline number.

## Rerank latency

Hybrid p50 was **2.487 s** on CPU versus **0.063 s** for dense retrieval. The MiniLM cross-encoder is the cost of the precision/recall gain. CI caches the weights; it does not hide the latency.

## Cosine cutoff over-declines

v0.2 decline precision was **28.1%**: the 0.80 cosine cutoff dropped many answerable queries as well as the out-of-KB probes. Hybrid decline precision was 100% on this set.

## Known retrieval misses that hybrid did not fully cure

`generator_nde_bearing` still ranked the glossary first. `hss_bearing_partial_load` also put the glossary on top. Source-level citation still passed because the labelled note was in the top 5. Chunk precision is the metric that shows the miss.
