# API and local-compute budget

This repo runs a **local** stack. There is no paid hosted LLM in the default path. The weekly cap is still written down so evals do not silently grow.

## Models

| Role | Model | Where |
| --- | --- | --- |
| Dev and published eval chat | `qwen2.5:3b` via Ollama | `configs/rag.yaml` |
| Embeddings | `BAAI/bge-small-en-v1.5` on CPU | ingest and retrieve |
| Rerank | `cross-encoder/ms-marco-MiniLM-L-6-v2` on CPU | hybrid retrieval |
| Unit tests | hash embedder + mock reranker | `--embed-mode mock` |

Do not switch the published eval to a paid API without recording the new cap here.

## Weekly cap

- Chat: **local Ollama only**. Treat one full golden retrieval eval plus one 30-task governed eval as the weekly ceiling for this machine.
- Embeddings and rerank: CPU. First download of `bge-small` (~130 MB) and the MiniLM cross-encoder (~80 MB) is a one-time cost.
- If a run would repeat the 30-task LLM eval more than **twice in one week**, stop and reuse `results/eval_v020_progress.json` or the LLM disk cache.

## Cache directories

| Cache | Path | Key |
| --- | --- | --- |
| Embeddings | `storage/cache/embeddings/` | `(embed_model, query-or-text)` |
| Eval LLM calls | `storage/cache/llm/` | SHA-256 of the prompt |

`storage/` is gitignored. Delete `storage/cache/` to force a cold run. Unit tests set `embed_mode=mock`, which disables both caches.

## Stop rule

Stop an eval and do not start another if:

1. Ollama is swapping or a single generate call exceeds `ollama_request_timeout`.
2. The same prompt is being recomputed because the cache directory was wiped mid-run.
3. A proposed change would add a paid API without a new weekly dollar cap in this file.
