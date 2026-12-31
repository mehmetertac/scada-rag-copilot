# Changelog

## Unreleased

### Added

- `docs/PYTHON_FILES.md`: file-by-file description of `scripts/` and `src/`, plus an explanation of the pipeline chart.
- Golden retrieval set `evals/golden.jsonl` (50 tasks, 18% decline) and labeling protocol `docs/EVAL_GOLDEN.md`.
- Hybrid retrieval: BM25 + dense reciprocal rank fusion, MiniLM cross-encoder rerank, structured decline.
- Plain-Python tool loop in `src/scada_rag/loop.py` with governor whitelist and fake-LLM tests.
- Disk cache for embeddings and eval LLM calls; `docs/API_BUDGET.md`.
- Retrieval eval table vs the v0.2 vector baseline; GitHub Actions smoke on Ubuntu and Windows.

### Changed

- Default `kb.retrieve` path is hybrid+rerank. Vector mode remains callable for the baseline column.
- Ingest writes stable `chunk_id` values and `storage/chunks.jsonl`. Re-run ingest after upgrade.
- `docs/PYTHON_FILES.md` now describes the Week 21 modules at the same depth as the rest of the package, including hybrid retrieve, decline, `loop.py`, and the golden eval.

## [0.2.0] - 2026-12-23

### Added

- Whitelisted read-only tools: `kb.retrieve`, `alarms.query`, `twin.score`, `twin.rul`.
- Governance layer: whitelist, step budget, approval for side-effect intent, numbers rendered from tool facts.
- Persistent JSONL audit trail per run.
- Read-only SQLite history built from a committed T01/T06 SCADA extract and a synthetic alarm log.
- Thirty-task eval with retrieval-only, governed, and no-governance variants.
- README sections for the O&M desk and the advisory-only statement.

### Changed

- `kb.retrieve` drops hits below a relevance cutoff tuned on the five sanity queries.
- Architecture docs now mark which box is the LLM and which boxes are deterministic.

## [0.1.0] - 2026-11-03

### Added

- `AlarmPayload` and deterministic retrieval query formulation from alarm + SCADA tags + optional SHAP context.
- `RootCauseAgent.propose`: retrieve → Ollama JSON → citation gate; abstains with **no grounded cause found** when citations fail.
- `grounding.py` citation gate (source must match a retrieved chunk; quote must be a verbatim substring).
- Twelve labelled synthetic alarms in `eval/alarms.yaml` and `python -m scada_rag.eval_alarms` (RAG vs no-retrieval baseline).
- Demo notebook: sanity queries + one grounded alarm.
- Tests for alarms, grounding, agent (injectable completer), and eval YAML load.

### Unchanged from day 1

- Local wind-turbine knowledge base, `bge-small` ingest, Chroma store, five-query sanity check.

[0.2.0]: https://github.com/mehmetertac/scada-rag-copilot/releases/tag/v0.2.0
[0.1.0]: https://github.com/mehmetertac/scada-rag-copilot/releases/tag/v0.1.0
