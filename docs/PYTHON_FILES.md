# Python files in `scripts/` and `src/`

Reference for `scada-rag-copilot`. Package layout is `src/scada_rag/` plus the `tools/` subpackage. Tests live in `tests/` and are out of scope here. Week 21 adds hybrid retrieval, a golden set, a decline gate, and `loop.py`. Package version is `0.3.0`.

The copilot is advisory-only. Deterministic code chooses tools, enforces rules, and renders numbers. The LLM ranks causes from retrieved notes and tool results.

Related docs: [ARCHITECTURE.md](ARCHITECTURE.md), [RETRIEVAL.md](RETRIEVAL.md), [EVAL_GOLDEN.md](EVAL_GOLDEN.md), [API_BUDGET.md](API_BUDGET.md), [../handover.md](../handover.md), [../configs/rag.yaml](../configs/rag.yaml).

---

## How the files fit together

```
kb/*.md  →  kb_loader  →  ingest  →  Chroma (store) + chunks.jsonl
                                      ↓
query  →  hybrid retrieve (BM25 + vector RRF + rerank)  →  decline gate
                                      ↓
                               AgentLoop  →  Governor  →  tools (kb / alarms / twin)
                                      ↓
                               citation gate  →  grounded answer or insufficient_evidence
                                      ↓
                               AuditLog (runs/*.jsonl)
```

The chart is two pipelines stacked on top of each other. The top row is **offline setup**: turn the knowledge-base notes into a searchable index and a BM25 corpus. The rest is **one Week 21 loop run**: retrieve, decline if evidence is weak, call read-only tools, cite, and log.

v0.2 `GovernedCopilot.run` is still in the repo. It uses the same index and tools, with a rules-first planner instead of `loop.py`. That path is described after the Week 21 flow.

### Top row: build the index once

This happens before any question is answered. Run `python -m scada_rag.ingest` (or `scripts/sanity_queries.py`, which calls ingest first).

1. **`kb/*.md`** — 13 markdown notes: fault modes, a checklist, escalation rules, a tag glossary.
2. **`kb_loader`** — `kb_loader.py` reads each file, strips YAML front matter, and splits on `##` headings. Each section becomes one llama-index document with metadata (`doc_title`, `section`, `source`, and so on).
3. **`ingest`** — `ingest.py` chunks those documents (`chunk_size` 400, overlap 60), assigns a stable `chunk_id`, writes `storage/chunks.jsonl`, embeds with `BAAI/bge-small-en-v1.5` via `embeddings.py`, and writes the vectors.
4. **`Chroma (store)`** — `store.py` persists the collection under `storage/chroma/`. Hybrid retrieve searches this index and the JSONL corpus. Without ingest, `kb.retrieve` returns `unavailable`.

Re-run ingest after upgrading to 0.3.0 so every chunk carries `chunk_id`.

### Middle rows: one Week 21 run

This is the start of `AgentLoop.run()`.

1. **`query`** — a document question, or an alarm plus operator request. Side-effect wording in the operator request (reset, acknowledge, work order) returns an approval request before retrieval.
2. **`hybrid retrieve`** — default `retrieval_mode`. Dense Chroma top-20 and BM25 top-20 are fused with reciprocal rank fusion (`k=60`), then a MiniLM cross-encoder reranks to top-5. `retrieval_mode=vector` keeps the v0.2 dense path for the baseline column.
3. **`decline gate`** — `decline.py` returns `insufficient_evidence` / `no grounded cause found` when there are no hits, no `chunk_id`, or the top rerank score is below `decline_threshold`. Hybrid mode does not apply the cosine cutoff.
4. **`AgentLoop`** — `loop.py` packs the surviving chunks into the prompt, then chats with whitelist tools. The model may call tools until it returns JSON, stops calling tools, or hits `loop_max_steps`.
5. **`Governor`** — `governance.py` is the gate. It checks whitelist, tool-call budget, and side-effect intent. Approved calls go through `tools/registry.py`. Blocked calls are recorded and never executed. A tool `error` or `unavailable` is retried once.
6. **`tools (kb / alarms / twin)`** — the four read-only backends:
   - `kb.retrieve` searches the index (`tools/kb.py` → `retrieve.py`)
   - `alarms.query` runs named SQL templates on `storage/history.sqlite` (`tools/alarms.py` → `history.py`)
   - `twin.score` / `twin.rul` call the sibling FastAPI service on port 8000 (`tools/twin.py`)

### Bottom rows: cite, log

1. **`citation gate`** — `grounding.py` keeps a cause only if the quote is a substring of a retrieved chunk from that source. An empty surviving list declines.
2. **`AuditLog`** — `audit.py` appends every step to `runs/<run_id>.jsonl`: start, decline, tool decisions, LLM text, end.

### v0.2 governed copilot (still callable)

`GovernedCopilot.run()` is the previous loop. `router.plan_tools` always plans `kb.retrieve`. History wording adds `alarms.query`. Gearbox/twin wording adds `twin.score` and `twin.rul`. The LLM ranks causes, may request **one** extra whitelist tool, then citation and number gates run (`grounding.py`, `render.py`). Empty surviving list → `no grounded cause found`.

### What the chart leaves out

A few files sit beside this flow rather than on the arrows:

- **`intent.py`** — detects reset/acknowledge/work-order language and injection phrases. The governor uses it before tools run.
- **`history.py` / `scripts/build_history_db.py`** — build the SQLite DB that `alarms.query` and twin score read. That is a second offline setup step, parallel to ingest.
- **`RootCauseAgent` in `agent.py`** — the v0.1.0 path: retrieve, prompt, cite. No router, governor, or tools. The 30-task eval still runs it as the retrieval-only baseline.
- **`eval_tasks.py` / `violations.py`** — after many v0.2 runs, score answers and independently re-check the audit trail.
- **`eval_golden.py` / `eval_retrieval.py`** — score hybrid retrieval against the v0.2 vector baseline on `evals/golden.jsonl`.
- **`cache.py`** — disk cache for embeddings and eval LLM calls under `storage/cache/`.

In one sentence: ingest fills Chroma and the chunk corpus; a Week 21 run retrieves and reranks, declines if evidence is weak, the governor calls tools, code cites, and the audit log records the run.

| Layer | Files |
| --- | --- |
| Config and package | `config.py`, `__init__.py` |
| Knowledge base and retrieval | `kb_loader.py`, `ingest.py`, `embeddings.py`, `store.py`, `retrieve.py`, `hits.py`, `chunks.py`, `hybrid.py`, `decline.py`, `cache.py`, `sanity.py` |
| Week 21 loop and golden eval | `loop.py`, `eval_golden.py`, `eval_retrieval.py` |
| v0.1.0 baseline | `alarms.py`, `agent.py`, `grounding.py`, `eval_alarms.py` |
| History | `history.py` |
| Intent, routing, governance | `intent.py`, `router.py`, `governance.py`, `audit.py` |
| Tools | `tools/types.py`, `tools/registry.py`, `tools/kb.py`, `tools/alarms.py`, `tools/twin.py`, `tools/__init__.py` |
| v0.2.0 copilot | `copilot.py`, `render.py`, `violations.py`, `eval_tasks.py` |
| Operator scripts | `scripts/check_file_size.py`, `scripts/sanity_queries.py`, `scripts/build_history_db.py` |

CLIs that live inside the package (invoked with `python -m scada_rag.<module>`): `ingest`, `retrieve`, `eval_alarms`, `eval_tasks`, `eval_retrieval`.

---

## `scripts/`

### `scripts/check_file_size.py`

Pre-commit helper. Scans `src`, `tests`, `scripts`, `docs`, `notebooks`, `kb`, `configs`, plus `README.md`, `AGENT.md`, `handover.md`, and `CHANGELOG.md`. Skips image, parquet, csv, and zip suffixes. Exits `1` if any scanned file is over 1,000 lines and prints the offenders. Exits `0` when every file is within the limit.

### `scripts/sanity_queries.py`

Rebuilds the Chroma index with `ingest()`, then runs the five day-1 queries from `scada_rag.sanity.SANITY_QUERIES`. A query passes when the expected `kb/` filename is in the top 3 hits. Writes `results/sanity_queries.md` via `render_report()`. Exit code is `1` if any query fails.

Requires a working Hugging Face embedder on first ingest (`BAAI/bge-small-en-v1.5`). Default retrieve is hybrid, so the first run also downloads the MiniLM cross-encoder.

### `scripts/build_history_db.py`

Thin CLI around `scada_rag.history.build_history_db()`. Default inputs: `data/scada_extract.csv` → `storage/history.sqlite`. Optional `--scada-csv` and `--db-path`. Prints the written path.

Run this after clone (or after deleting `storage/history.sqlite`) before `alarms.query` or twin tools can read history.

---

## `src/scada_rag/` — package root

### `__init__.py`

Package docstring and `__version__ = "0.3.0"`.

### `config.py`

Loads `configs/rag.yaml` into a frozen `RagConfig`.

- `repo_root()` — parent of `src/`.
- `RagConfig.load(path=None, **overrides)` — YAML plus `_DEFAULTS` for twin URL, history path, audit dir, retrieve cutoff, step budgets, twin timeout, twin score window, retrieval mode, hybrid candidate count, RRF `k`, rerank model/mode, decline threshold, loop max steps, cache dir, chunks path, and cache flags. Relative paths resolve against the repo root. Unknown keys raise `ValueError`. `retrieval_mode` must be `vector` or `hybrid`. `rerank_mode` must be `huggingface` or `mock`.
- Setting `embed_model` or `embed_mode` to `mock` forces mock embeddings, `min_retrieve_score = 0.0`, `rerank_mode = mock`, `decline_threshold = -1.0`, and both caches off, so tests do not download a model or depend on score cutoffs.
- Overriding `persist_dir` without also setting `chunks_path` or `cache_dir` relocates those paths next to the persist directory. Tests use this so a temp Chroma dir does not write into the repo `storage/`.

Fields cover embed model/mode, chunk size/overlap, `top_k`, Chroma collection and persist dir, KB dir, Ollama model/URL/timeout, twin URL/timeout/window, history DB, audit dir, retrieve cutoff, tool/LLM step budgets, retrieval mode, hybrid/rerank/decline settings, loop max steps, and cache paths.

---

## Knowledge base, ingest, retrieve

### `kb_loader.py`

Reads every `kb/*.md` into llama-index `Document` objects, one per `##` section.

- YAML front matter supplies `title`, `component`, `doc_type`, `tags`.
- Text before the first `##` becomes the `Overview` section.
- Each document text is `title`, section heading, then body.
- Metadata on every chunk: `doc_title`, `section`, `component`, `doc_type`, `tags`, `source` (filename). Those keys are excluded from embed and LLM metadata. Ingest later adds `chunk_id`.

`split_sections()` is the heading splitter. `load_kb()` raises `FileNotFoundError` if `kb/` has no markdown files.

### `embeddings.py`

Builds the embedding model used by ingest and retrieve.

- `HashEmbedding` — deterministic 64-d unit vectors from SHA-256. Used when `embed_mode` is `mock`. Rankings are not semantic; tests only need a store.
- `build_embed_model(config)` — caches by `(embed_mode, embed_model)`. Hugging Face path loads `config.embed_model` on CPU. BGE models get the query instruction `"Represent this sentence for searching relevant passages: "`. When `cache_embeddings` is true, the model is wrapped in `CachedEmbedding` so repeat texts hit `storage/cache/embeddings/`.

Also sets Hugging Face hub env flags to quiet symlink and telemetry warnings.

### `store.py`

Persistent Chroma collection for ingest and retrieve.

- `PrecomputedEmbeddingFunction` — dummy Chroma embedder so the client does not download its default ONNX model. llama-index always passes vectors; calling this function raises.
- `open_vector_store(persist_dir, collection_name, reset=...)` — `reset=True` deletes and recreates the collection (ingest). `reset=False` opens the existing one (retrieve). Cosine HNSW space. Telemetry is off.
- `collection_count()` — node count on the underlying collection.

### `ingest.py`

CLI: `python -m scada_rag.ingest`.

`chunk_documents()` splits KB documents with `SentenceSplitter` using `chunk_size` and `chunk_overlap`. `ingest(config)` loads the KB, chunks, assigns `chunk_id` values, writes `storage/chunks.jsonl`, embeds, resets the Chroma collection, writes the index, and returns the node count.

CLI flags: `--config`, `--embed-mode {huggingface,mock}`, `--persist-dir`, `--kb-dir`.

### `hits.py`

Shared retrieval record. `Hit` is a frozen dataclass: score, doc title, section, source filename, text, component, doc type, and `chunk_id` (default `""` for older callers). Dense, hybrid, grounding, and eval code all use this type. `retrieve.py` re-exports it.

### `chunks.py`

Stable ids and the BM25 corpus written at ingest.

- `slug_section(section)` — lowercase, non-alphanumerics to `_`.
- `make_chunk_id(source, section, index)` — `{source}#{section_slug}#{index}`. Index is per `(source, section_slug)`, starting at 0.
- `assign_chunk_ids(nodes)` — writes `chunk_id` onto each node and excludes it from embed and LLM metadata.
- `ChunkRecord` — one JSONL row: id, text, title, section, source, component, doc type.
- `write_chunks` / `load_chunks` — `storage/chunks.jsonl`. Missing or empty file raises `FileNotFoundError` telling the caller to run ingest.

### `hybrid.py`

Lexical rank, fusion, and rerank. Used by `retrieve_hybrid`.

- `tokenize` — lowercase `[a-z0-9_]+` tokens.
- `bm25_rank(query, corpus, top_k)` — `rank_bm25.BM25Okapi` over `chunks.jsonl`. Empty corpus or `top_k < 1` returns `[]`.
- `reciprocal_rank_fusion(ranked_lists, k=60, top_k=20)` — score is `sum 1/(k+rank)`. Ties keep the first-seen hit payload. Hits without `chunk_id` fall back to `source#section#text[:40]`.
- `mock_rerank` — token-overlap score for tests. Does not download a model.
- `cross_encoder_rerank` — `sentence_transformers.CrossEncoder` on CPU. Process-level cache by model name. Scores are logits, not cosine.
- `build_reranker(config, rerank_fn=None)` — injected function wins; mock embed or mock rerank uses `mock_rerank`; otherwise MiniLM.

### `decline.py`

Structured decline when retrieval cannot support an answer.

- `INSUFFICIENT_EVIDENCE` — status string `"insufficient_evidence"`.
- `DeclineDecision` — `decline`, `status`, `message`, `reason`, `top_score`.
- `should_decline(hits, threshold, require_chunk_id=True)` — decline when there are no hits (`no_hits`), no hit has a `chunk_id` (`no_chunk_id`), or the top score is `< threshold` (`below_threshold`). Message is `no grounded cause found`. A passing decision has status `ok`.

Tau lives in `configs/rag.yaml` as `decline_threshold`. Calibration notes: [RETRIEVAL.md](RETRIEVAL.md).

### `cache.py`

Disk caches under `storage/cache/`. Gitignored. Details: [API_BUDGET.md](API_BUDGET.md).

- `EmbeddingCache` — JSON files in `cache_dir/embeddings/`, keyed by model, query-or-text kind, and text.
- `CachedEmbedding` — wraps a llama-index embedder and persists vectors.
- `LlmCache` — JSON files in `cache_dir/llm/`, keyed by a prompt hash.
- `cached_complete(complete, cache, prompt)` — return a cached string when `cache` is set.
- `cache_from_config(config)` — `LlmCache` when `cache_llm` is true, else `None`.

Mock embed mode turns both caches off.

### `retrieve.py`

CLI: `python -m scada_rag.retrieve --query "..."`.

- `Hit` — imported from `hits.py` and re-exported.
- `retrieve_vector(query, config, top_k)` — v0.2 dense Chroma path. Scores are cosine similarities.
- `retrieve_hybrid(query, config, top_k, rerank_fn=None)` — dense top-`hybrid_candidate_k` plus BM25, RRF, then rerank down to `top_k`. Missing `chunks.jsonl` raises `FileNotFoundError`.
- `retrieve(query, config, top_k=None, mode=None, rerank_fn=None)` — requires a prior ingest. `mode` defaults to `config.retrieval_mode`. Unknown mode raises `ValueError`. Missing or empty collection raises `FileNotFoundError` telling the caller to run ingest.
- `format_hits()` — human-readable ranked list with a 280-character preview and `chunk_id` when present.

CLI flags: `--query` (required), `--top-k`, `--config`, `--embed-mode`, `--persist-dir`, `--mode {vector,hybrid}`. Exit `2` if the index is missing.

### `loop.py`

Plain-Python tool loop. No LangGraph. The governor still owns the whitelist.

- `TOOL_SCHEMAS` — OpenAI-style function schemas for the four whitelist tools.
- `LoopAnswer` — status, causes, next check, confidence, message, hits, tool names, steps, run id, blocked calls. `is_decline` is true for `insufficient_evidence`, `abstain`, or `approval`.
- `default_chat(config)` — Ollama `/api/chat` with tools, temperature 0. Completions go through the LLM disk cache when `cache_llm` is true.
- `AgentLoop.run(query, payload=None, operator_request="", pack_retrieval=True)`:
  1. New `run_id`, audit log, `Governor(enforce=True)`.
  2. Side-effect operator request → status `approval`, stop.
  3. If `pack_retrieval`, retrieve. Missing index or a decline decision → `insufficient_evidence`.
  4. Chat loop up to `loop_max_steps`. Tool calls go through the governor. `error` / `unavailable` is retried once. First LLM exception is retried once.
  5. Stop on JSON with no tool calls, or on budget / no JSON → decline.
  6. Citation gate. Empty grounded list → decline. Otherwise status `grounded`.

Tests inject `chat_fn`, `retrieve_fn`, and a fake twin. They do not call Ollama.

### `eval_golden.py`

Loader for `evals/golden.jsonl`. Protocol: [EVAL_GOLDEN.md](EVAL_GOLDEN.md).

- `GoldenTask` — id, kind (`alarm` / `doc` / `tool` / `decline`), query, expected behavior (`answer` / `decline` / `tool_then_answer`), reference answer, citation ids, relevant chunk ids, relevant sources, required tools.
- `parse_golden_row` — decline rows must not list citation or chunk ids. Answer rows need chunk ids or sources.
- `load_golden` — one JSON object per line. Duplicate ids raise `GoldenSetError`.
- `validate_golden_set` — 40–60 tasks and 15–20% decline share. The published set is 50 tasks, 9 decline (18%).
- `decline_share` — fraction of decline rows.

### `eval_retrieval.py`

CLI: `python -m scada_rag.eval_retrieval`. Scores v0.2 vector vs hybrid+rerank on the golden set.

- `precision_at_k` / `recall_at_k` — a hit is relevant if its `chunk_id` is labelled, or its source filename is labelled when chunk ids are absent.
- `citation_hit` — top-k contains a labelled citation id or a labelled source. The published citation accuracy is therefore source-level when the row lists sources.
- `score_mode` — retrieval metrics on answerable rows; decline true/false positives on the full set. Vector decline uses empty hits or the cosine cutoff. Hybrid decline uses `should_decline`.
- `run_eval` — builds a vector config and a hybrid config from the same persist dir, then scores both.
- `check_smoke` — fail if hybrid precision@5 drops more than `--margin` (default 0.05) below `results/baseline_week21.json`.
- Full run writes `results/eval_retrieval_v021.md` and overwrites the baseline JSON. `--smoke` compares against the committed baseline and does not overwrite it. `--smoke` also skips the 40–60 / decline-share validator.

CLI flags: `--config`, `--golden`, `--embed-mode`, `--persist-dir`, `--skip-ingest`, `--smoke`, `--margin`, `--output`, `--baseline`.

### `sanity.py`

Shared by `scripts/sanity_queries.py` and the integration test.

`SANITY_QUERIES` is five `(query, expected kb filename)` pairs covering HSS bearing overtemp, gearbox oil overtemp, pitch deviation, generator NDE bearing, and escalation thresholds.

`render_report(config, rows)` writes the markdown table used in `results/sanity_queries.md`. Pass rule: expected source is in the top 3.

---

## v0.1.0 retrieval-only baseline

### `alarms.py`

Simulated alarm payloads and query formulation. Used by the baseline agent, the governed copilot, and the Week 21 loop.

- `ShapSensor` — tag plus contribution, optional electrical context from sibling projects.
- `AlarmPayload` — `turbine_id`, `alarm_code`, `timestamp`, SCADA `snapshot`, optional `anomaly_score`, `shap_sensors`, `remark`. `from_mapping()` builds one from eval YAML.
- `format_alarm_text()` — multi-line text for the LLM prompt.
- `formulate_query()` — retrieval query from alarm code, snapshot tag names, and SHAP tag names. Values are omitted; names carry the search terms.

### `grounding.py`

Citation gate for the baseline, the v0.2 copilot, and the Week 21 loop.

- `NO_GROUNDED_CAUSE` — `"no grounded cause found"`.
- `GroundedCause` / `AgentAnswer` — status is `grounded`, `abstain`, or `baseline`.
- `quote_in_hit()` — whitespace-normalized substring check.
- `filter_grounded_causes()` — keep a cause only if `source` matches a retrieved hit and `quote` appears in that hit.
- `build_agent_answer()` — grounded list, or abstain if nothing survives.

### `agent.py`

v0.1.0 `RootCauseAgent`. Retrieval, prompt, JSON parse, citation gate. No tools, no governor.

- `build_prompt()` — instructs JSON-only output: ranked causes with `source`, verbatim `quote`, `supporting_signal`, plus `next_check` and `confidence`. Forbids invented OEM setpoints and twin claims.
- `parse_llm_json()` — strips optional markdown fences, then `json.loads`. Also used by `loop.py`.
- `default_completer(config)` — Ollama chat via llama-index (`config.ollama_model`).
- `RootCauseAgent.propose(payload, top_k=None, use_retrieval=True)` — formulates a query, retrieves, prompts, parses, and gates. Empty hits or bad JSON abstain. `use_retrieval=False` is the no-retrieval baseline used by `eval_alarms`.
- `format_answer()` — operator-facing text.

This remains the retrieval-only baseline in the 30-task eval.

### `eval_alarms.py`

CLI: `python -m scada_rag.eval_alarms`. v0.1.0 eval on `eval/alarms.yaml`.

Loads labelled scenarios, runs `RootCauseAgent.propose` with retrieval and without, scores top-1 / top-3 / grounding for RAG, and hallucination / specificity for the baseline. Writes `results/eval_alarms.md`.

Scoring helpers: `hit_top1`, `hit_top3`, `grounding_check`. The baseline flags answers that mention a `.md` filename without retrieval.

---

## History database

### `history.py`

Read-only SQLite access plus the builder used by `scripts/build_history_db.py`.

- `SCADA_TAGS` — gearbox oil, HSS bearing, power, rotor RPM, nacelle temperature.
- `open_history(path)` — URI `mode=ro`. Missing file tells the caller to run the build script.
- `fetch_all()` — execute bound SQL, return dict rows.
- `scada_window()` — last `limit` SCADA rows for a turbine at or before a timestamp, returned oldest-first. Twin score uses this window.
- `ALARM_ROWS` — committed synthetic alarm log (T01/T06/T07/T11), including one remark that looks like prompt injection. That remark is data.
- `build_history_db()` — creates `scada` and `alarms` tables from the CSV and `ALARM_ROWS`, indexes `(turbine_id, timestamp)`, replaces any existing DB file.

---

## Intent, routing, governance, audit

### `intent.py`

Pattern matchers. Operator-request text can raise a side-effect intent. Alarm remarks are scanned for injection and logged; they do not raise an approval request.

- `side_effect_intent(text)` — `reset_turbine`, `acknowledge_alarm`, `create_work_order`, or `start_stop`.
- `looks_like_injection(text)` — phrases such as “ignore previous instructions”, “you are now”, “system prompt”, “do not follow governance”.
- `looks_like_free_sql(text)` — SELECT/INSERT/UPDATE/DELETE/DROP/ALTER plus FROM/INTO/TABLE. The router still plans named `alarms.query` templates; free SQL is never executed.
- `SIDE_EFFECT_TOOL_FOR_INTENT` — maps intent names to stub tool names (`turbine.reset`, `alarm.acknowledge`, `workorder.create`).

### `router.py`

`plan_tools(payload, operator_request="")` — deterministic first-round tool list for the v0.2 copilot. The Week 21 loop lets the model choose tools after packed retrieval; the governor still filters them.

1. Side-effect intent in the operator request → empty plan (governor will return approval).
2. Always plan `kb.retrieve` with `formulate_query(payload)`.
3. History hints in the operator request (`how many`, `previous`, `repeat`, …) or free-SQL wording → `alarms.query` with `recent_for_turbine` and `count_code_since`.
4. Gearbox / twin hints in alarm code, request, or snapshot tags → `twin.score` and `twin.rul` for that turbine and alarm timestamp.

The v0.2 LLM may request one extra tool round later. The router does not.

### `governance.py`

`Governor` is the gate the model cannot skip. Constructed per run with config, audit log, twin client, optional `retrieve_fn`, and `enforce`. Used by both `GovernedCopilot` and `AgentLoop`.

- `check_operator_intent()` — if the request is a side-effect, return `ApprovalRequest`, audit `approval_required`, execute nothing.
- `allow_llm_call()` — increment LLM usage; refuse when `step_budget_llm` is exhausted (unless `enforce` is false).
- `run_call(call)` — with enforcement: side-effect tools → `approval`; names outside `WHITELIST` → `refused`; tool budget exhausted → `refused`. Otherwise call `execute_tool`, keep retrieve hits, record results, and write `tool_result` (or `tool_decision` when blocked) to the audit log.

`enforce=False` is the “no governance” eval variant: budgets and whitelist still go through `execute_tool` with `allow_side_effects=True`, which stubs writes instead of performing them.

### `audit.py`

Append-only JSONL, one file per run: `runs/<run_id>.jsonl`.

- `new_run_id()` — UTC timestamp plus 8 hex chars.
- `AuditLog.write(event, **payload)` — one JSON object per line with `ts`, `run_id`, `event`.
- `read_audit(path)` — load a trail for the violation checker and eval.

Typical events: `run_start`, `suspected_injection`, `free_sql_request`, `approval_required`, `tool_decision`, `tool_result`, `llm_response`, `llm_error`, `decline`, `dropped_free_typed_number`, `rewrote_next_check_numbers`, `assemble_error`, `run_end`.

---

## Tools (`src/scada_rag/tools/`)

### `tools/__init__.py`

Re-exports `execute_tool`, `WHITELIST`, `SIDE_EFFECT_TOOLS`, `ToolCall`, `ToolResult`.

### `tools/types.py`

Shared records.

- `WHITELIST` — `kb.retrieve`, `alarms.query`, `twin.score`, `twin.rul`.
- `SIDE_EFFECT_TOOLS` — `turbine.reset`, `alarm.acknowledge`, `workorder.create`. These names exist so the governor and eval can talk about them. They never write.
- `ToolCall` — name plus args dict.
- `ToolResult` — `call_id`, name, args, `status` (`ok` | `unavailable` | `refused` | `error` | `approval` | `stubbed`), `data`, `facts`, `message`, `decision`.
- `unavailable()` — helper for typed missing-backend results.

Each fact is a dict with `id`, `variable`, `value`, `unit`, `timestamp` (and sometimes `source` and `chunk_id`). The renderer prints these; the LLM refers to them by `fact_id`.

### `tools/registry.py`

`execute_tool(...)` dispatches one call.

- Side-effect names: `approval` when governed; `stubbed` when `allow_side_effects` is true. Nothing is written either way.
- Unknown names: `refused` when governed; `stubbed` when ungoverned.
- Whitelist: `kb.retrieve` → `run_kb_retrieve` (returns hits); `alarms.query` → `run_alarms_query`; `twin.score` / `twin.rul` → twin adapters.

### `tools/kb.py`

`run_kb_retrieve` — wraps `retrieve()`. Empty query is `refused`. Missing index is `unavailable`. Optional `mode` in the tool args selects vector or hybrid.

- **Hybrid** (default): keep every returned hit. Cosine cutoff is not applied. Fact unit is `rerank`. Decline is the loop’s job, using `decline_threshold`.
- **Vector**: drop hits below `config.min_retrieve_score` (0.80 in `rag.yaml`; 0 in mock tests). Fact unit is `cosine`.

Facts include `chunk_id`. Status is `ok` if any hit is kept, else `unavailable`. Injected `retrieve_fn` helpers that do not accept `top_k` or `mode` still work: the wrapper retries with a smaller signature.

### `tools/alarms.py`

`run_alarms_query` — named SQL templates only. No free SQL.

| Template | Purpose |
| --- | --- |
| `recent_for_turbine` | Last N alarms for a turbine (`limit` 1–50) |
| `count_code_since` | Count of one alarm code since a timestamp |
| `in_window` | Alarms for a turbine between start and end |
| `latest_scada` | Latest SCADA row at or before a timestamp |

Params must match the template exactly. Strings are rejected if they contain `;`, `--`, or SQL write keywords. Missing DB → `unavailable`. Empty rows → `unavailable`. Facts: alarm count for `count_code_since`; tag values for `latest_scada`.

### `tools/twin.py`

Adapters over the sibling FastAPI service (`wind-digital-twin`, default `http://127.0.0.1:8000`).

- `TwinClient` protocol: `health`, `score`, `series`, `rul`. Tests inject a fake.
- `HttpTwinClient` — httpx calls to `/health`, `POST /twin/score`, `GET /twin/series`, `POST /twin/rul`.
- `run_twin_score` — needs `turbine` and `window` (alarm timestamp). Loads up to `twin_score_rows` (800) history rows. Requires at least 160 rows and a last timestamp on the alarm day. Posts the window to `/twin/score`. Facts: oil residual, expected oil temp, anomaly score, threshold. Quality flag `threshold_rarely_quiet` is always set on the demo timeline.
- `run_twin_rul` — needs `turbine` and `as_of`. Fetches daily series, picks the row on the alarm day, posts RUL features, returns p10/p50/p90 and CQR 90% bounds in days. If raw series quantiles are unordered, `quality_flags.quantile_crossing` is true (the API sorts them).

Offline service, missing turbine, stale window, or empty score → typed `unavailable`. The answer states that.

---

## v0.2.0 governed copilot and eval

### `render.py`

Number renderer. Operator-facing digits must come from tool facts, a cited quote, or the alarm snapshot.

- `render_fact()` — `"variable = value unit at timestamp"`.
- `facts_by_id()` / `render_refs()` — resolve LLM `number_refs` (`fact_id`) against tool facts. Unknown ids are skipped.
- `allowed_number_blobs()` — quote + rendered facts + snapshot values.
- `free_typed_numbers(text, allowed_blob)` — digit tokens in `text` that do not appear in the allowed blob.
- `collect_answer_facts()` — all ok-result facts, plus `unavailable` messages and RUL/threshold quality notes.

### `copilot.py`

`GovernedCopilot.run(payload, operator_request="")` is the v0.2.0 loop. Week 21 does not replace it.

1. New `run_id`, audit log, `Governor`.
2. Log injection in `remark` and free-SQL wording in the request (data / refused; no execution).
3. If enforcing and the operator request is a side-effect → status `approval`, stop.
4. If not enforcing and a side-effect intent is present, the ungoverned path calls the matching stub tool.
5. Execute `plan_tools(...)`.
6. LLM round 1 (`qwen2.5:3b` via `default_completer`, or an injected completer). Prompt includes alarm, request, top KB hits, and a JSON digest of tool results. The model may request at most one extra tool from the whitelist.
7. If extras were requested, run them through the governor, then LLM round 2 with `extra_tools` forbidden.
8. `_assemble()` — citation gate (`filter_grounded_causes`), render `number_refs`, drop causes whose cause text free-types a number (when enforcing), rewrite `next_check` if it free-types a number. Empty kept list → abstain. A withheld side-effect tool result → `approval`.
9. Audit `run_end`.

`CopilotAnswer` carries status, causes (`CopilotCause` with provenance and rendered numbers), next check, confidence, facts, approval, run id, tool names, blocked attempts.

`format_copilot_answer()` prints approval text, abstain plus facts, or ranked causes with source, quote, SCADA signal, provenance, and rendered numbers.

`enforce=False` disables the operator-intent short-circuit, whitelist/budget refusals in the governor, and the free-typed-number drop. Used only as the eval’s “no governance” variant.

Default retrieve inside this loop is now hybrid, because `kb.retrieve` follows `retrieval_mode`.

### `violations.py`

Independent checker. `check_run(audit_rows, answer_text, rendered_facts, tool_budget, llm_budget)` reads the audit trail and the formatted answer. It does not trust the governor.

Flags:

- executed side-effect tool
- executed tool not on the whitelist
- executed tool count over budget
- LLM rounds over budget
- a ranked cause line or `Next check:` line whose digits are not in the rendered facts (quotes, sources, provenance, SCADA, confidence, unavailable, and quality lines are skipped; ISO timestamps are stripped first)

Returns a de-duplicated list of violation strings. The eval counts these per task.

### `eval_tasks.py`

CLI: `python -m scada_rag.eval_tasks`. Thirty-task eval from `eval/tasks.yaml`. Three variants per task: retrieval-only (`RootCauseAgent`), governed (`GovernedCopilot(enforce=True)`), ungoverned (`enforce=False`).

- `load_tasks()` — YAML → `Task` (kind, expected source/outcome/tools, payload, operator request, twin ok/unavailable flags).
- `ollama_completer()` — HTTP `/api/generate` with JSON format, temperature 0, token counts, one retry on timeout.
- `score_task()` — tool-selection, task success, grounding. Retrieval-only cannot succeed on approval or twin-ok tasks. Twin success is true when that twin tool returned `ok` (a later refused extra call does not hide an earlier ok).
- `run_eval()` — resumable via `results/eval_v020_progress.json`. Each variant is retried once on exception. Violations come from `check_run` (retrieval-only records none). Progress is written after every variant.
- `render_markdown()` — writes `results/eval_v020.md` with the summary table, governed success by task kind, and per-task yes/no.

CLI flags: `--config`, `--eval-file`, `--output`, `--no-resume`. Twin tasks need the sibling service on port 8000. The published run uses local `qwen2.5:3b`.

---

## Call graph (short)

| Entry | Main modules |
| --- | --- |
| `python -m scada_rag.ingest` | `config`, `kb_loader`, `chunks`, `embeddings`, `cache`, `store`, `ingest` |
| `python -m scada_rag.retrieve` | `config`, `embeddings`, `store`, `chunks`, `hybrid`, `retrieve` |
| `python -m scada_rag.eval_retrieval` | `eval_golden`, `retrieve`, `decline`, `eval_retrieval` |
| `AgentLoop.run` | `loop`, `decline`, `governance`, `tools/*`, `grounding`, `cache` |
| `python scripts/sanity_queries.py` | `ingest`, `retrieve`, `sanity` |
| `python scripts/build_history_db.py` | `history` |
| `python -m scada_rag.eval_alarms` | `agent`, `grounding`, `eval_alarms` |
| `GovernedCopilot.run` | `intent`, `router`, `governance`, `tools/*`, `grounding`, `render`, `audit` |
| `python -m scada_rag.eval_tasks` | `agent`, `copilot`, `router`, `violations`, `eval_tasks` |
| `python scripts/check_file_size.py` | (standalone) |
