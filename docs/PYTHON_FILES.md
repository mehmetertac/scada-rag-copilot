# Python files in `scripts/` and `src/`

Reference for `scada-rag-copilot`. Package layout is `src/scada_rag/` plus the `tools/` subpackage. Tests live in `tests/` and are out of scope here. Week 21 adds hybrid retrieval, a golden set, and `loop.py`.

The copilot is advisory-only. Deterministic code chooses tools, enforces rules, and renders numbers. The LLM ranks causes from retrieved notes and tool results.

Related docs: [ARCHITECTURE.md](ARCHITECTURE.md), [../handover.md](../handover.md), [../configs/rag.yaml](../configs/rag.yaml).

---

## How the files fit together

```
kb/*.md  →  kb_loader  →  ingest  →  Chroma (store)
                                      ↓
alarm + request  →  router.plan_tools  →  Governor  →  tools (kb / alarms / twin)
                                      ↓
                               GovernedCopilot  →  LLM  →  grounding + render
                                      ↓
                               AuditLog (runs/*.jsonl)
```

The chart is two pipelines stacked on top of each other. The top row is **offline setup**: turn the knowledge-base notes into a searchable index. The rest is **one copilot run**: take an alarm, call read-only tools, let the LLM explain, then gate and log the answer.

### Top row: build the index once

This happens before any alarm is answered. Run `python -m scada_rag.ingest` (or `scripts/sanity_queries.py`, which calls ingest first).

1. **`kb/*.md`** — 13 markdown notes: fault modes, a checklist, escalation rules, a tag glossary.
2. **`kb_loader`** — `kb_loader.py` reads each file, strips YAML front matter, and splits on `##` headings. Each section becomes one llama-index document with metadata (`doc_title`, `section`, `source`, and so on).
3. **`ingest`** — `ingest.py` chunks those documents (`chunk_size` 400, overlap 60), embeds them with `BAAI/bge-small-en-v1.5` via `embeddings.py`, and writes the vectors.
4. **`Chroma (store)`** — `store.py` persists the collection under `storage/chroma/`. Later, `kb.retrieve` searches this index.

The downward arrow means: the live run uses that index. Without ingest, `kb.retrieve` returns `unavailable`.

### Middle row: one alarm, first tool round

This is the start of `GovernedCopilot.run()`.

1. **`alarm + request`** — an `AlarmPayload` (turbine, alarm code, timestamp, SCADA snapshot, optional remark) plus an optional operator request such as “how many times has this happened?”
2. **`router.plan_tools`** — `router.py` is rules only. It always plans `kb.retrieve`. History wording in the request adds `alarms.query`. Gearbox/twin wording adds `twin.score` and `twin.rul`. A side-effect request (reset, acknowledge, work order) yields an empty plan.
3. **`Governor`** — `governance.py` is the gate. It checks whitelist, tool-call budget, and side-effect intent. Approved calls go through `tools/registry.py`. Blocked calls are recorded and never executed.
4. **`tools (kb / alarms / twin)`** — the four read-only backends:
   - `kb.retrieve` searches Chroma (`tools/kb.py` → `retrieve.py`)
   - `alarms.query` runs named SQL templates on `storage/history.sqlite` (`tools/alarms.py` → `history.py`)
   - `twin.score` / `twin.rul` call the sibling FastAPI service on port 8000 (`tools/twin.py`)

The downward arrow from the router into `GovernedCopilot` is compressed. In the real loop, `GovernedCopilot` owns the run: it creates the governor, asks the router for the plan, and executes that plan. The chart splits “who plans/executes tools” from “who talks to the LLM and assembles the answer.”

### Bottom rows: explain, gate, log

1. **`GovernedCopilot`** — `copilot.py` builds a prompt from the alarm, the request, the retrieved KB snippets, and a JSON digest of tool results.
2. **`LLM`** — local `qwen2.5:3b` via Ollama. It returns JSON: ranked causes with a `source` filename, a verbatim `quote`, `provenance` call ids, and `number_refs` pointing at tool facts. It may request **one** extra whitelist tool; that extra call goes back through the Governor, then a second LLM round with no further tools.
3. **`grounding + render`** — deterministic checks after the model:
   - `grounding.py` keeps a cause only if the quote is a substring of a retrieved chunk from that source
   - `render.py` prints numbers from tool facts (`variable = value unit at timestamp`) and drops a cause whose text free-types a measured value
   - empty surviving list → `no grounded cause found`
4. **`AuditLog`** — `audit.py` appends every step to `runs/<run_id>.jsonl`: start, injection flags, tool decisions, LLM text, dropped numbers, end.

### What the chart leaves out

A few files sit beside this flow rather than on the arrows:

- **`intent.py`** — detects reset/acknowledge/work-order language and injection phrases. The governor uses it before tools run.
- **`history.py` / `scripts/build_history_db.py`** — build the SQLite DB that `alarms.query` and twin score read. That is a second offline setup step, parallel to ingest.
- **`RootCauseAgent` in `agent.py`** — the v0.1.0 path: retrieve, prompt, cite. No router, governor, or tools. The 30-task eval still runs it as the retrieval-only baseline.
- **`eval_tasks.py` / `violations.py`** — after many runs, score answers and independently re-check the audit trail.

In one sentence: ingest fills Chroma; a run routes the alarm, the governor calls tools, the LLM ranks causes, code cites and renders, and the audit log records the whole run.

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

Requires a working Hugging Face embedder on first ingest (`BAAI/bge-small-en-v1.5`).

### `scripts/build_history_db.py`

Thin CLI around `scada_rag.history.build_history_db()`. Default inputs: `data/scada_extract.csv` → `storage/history.sqlite`. Optional `--scada-csv` and `--db-path`. Prints the written path.

Run this after clone (or after deleting `storage/history.sqlite`) before `alarms.query` or twin tools can read history.

---

## `src/scada_rag/` — package root

### `__init__.py`

Package docstring and `__version__ = "0.2.0"`.

### `config.py`

Loads `configs/rag.yaml` into a frozen `RagConfig`.

- `repo_root()` — parent of `src/`.
- `RagConfig.load(path=None, **overrides)` — YAML plus `_DEFAULTS` for twin URL, history path, audit dir, retrieve cutoff, step budgets, twin timeout, and twin score window. Relative paths resolve against the repo root. Unknown keys raise `ValueError`.
- Setting `embed_model` or `embed_mode` to `mock` forces mock embeddings and `min_retrieve_score = 0.0` so tests do not depend on cosine cutoffs.

Fields cover embed model/mode, chunk size/overlap, `top_k`, Chroma collection and persist dir, KB dir, Ollama model/URL/timeout, twin URL/timeout/window, history DB, audit dir, retrieve cutoff, and tool/LLM step budgets.

---

## Knowledge base, ingest, retrieve

### `kb_loader.py`

Reads every `kb/*.md` into llama-index `Document` objects, one per `##` section.

- YAML front matter supplies `title`, `component`, `doc_type`, `tags`.
- Text before the first `##` becomes the `Overview` section.
- Each document text is `title`, section heading, then body.
- Metadata on every chunk: `doc_title`, `section`, `component`, `doc_type`, `tags`, `source` (filename). Those keys are excluded from embed and LLM metadata.

`split_sections()` is the heading splitter. `load_kb()` raises `FileNotFoundError` if `kb/` has no markdown files.

### `embeddings.py`

Builds the embedding model used by ingest and retrieve.

- `HashEmbedding` — deterministic 64-d unit vectors from SHA-256. Used when `embed_mode` is `mock`. Rankings are not semantic; tests only need a store.
- `build_embed_model(config)` — caches by `(embed_mode, embed_model)`. Hugging Face path loads `config.embed_model` on CPU. BGE models get the query instruction `"Represent this sentence for searching relevant passages: "`.

Also sets Hugging Face hub env flags to quiet symlink and telemetry warnings.

### `store.py`

Persistent Chroma collection for ingest and retrieve.

- `PrecomputedEmbeddingFunction` — dummy Chroma embedder so the client does not download its default ONNX model. llama-index always passes vectors; calling this function raises.
- `open_vector_store(persist_dir, collection_name, reset=...)` — `reset=True` deletes and recreates the collection (ingest). `reset=False` opens the existing one (retrieve). Cosine HNSW space. Telemetry is off.
- `collection_count()` — node count on the underlying collection.

### `ingest.py`

CLI: `python -m scada_rag.ingest`.

`chunk_documents()` splits KB documents with `SentenceSplitter` using `chunk_size` and `chunk_overlap`. `ingest(config)` loads the KB, chunks, embeds, resets the Chroma collection, writes the index, and returns the node count.

CLI flags: `--config`, `--embed-mode {huggingface,mock}`, `--persist-dir`, `--kb-dir`.

### `retrieve.py`

CLI: `python -m scada_rag.retrieve --query "..."`.

- `Hit` — frozen record in `hits.py`, re-exported here: score, doc title, section, source filename, text, component, doc type, `chunk_id`.
- `retrieve(query, config, top_k=None, mode=None)` — requires a prior ingest. `mode=vector` is the v0.2 dense path. `mode=hybrid` (default) runs BM25 + dense RRF and cross-encoder rerank. Missing or empty collection raises `FileNotFoundError` telling the caller to run ingest.
- `format_hits()` — human-readable ranked list with a 280-character preview.

CLI flags: `--query` (required), `--top-k`, `--config`, `--embed-mode`, `--persist-dir`, `--mode`. Exit `2` if the index is missing.

### `hits.py`, `chunks.py`, `hybrid.py`, `decline.py`, `cache.py`

- `hits.Hit` — shared retrieval record.
- `chunks.py` — stable `chunk_id`, write/load `storage/chunks.jsonl`.
- `hybrid.py` — BM25, reciprocal rank fusion, mock or MiniLM rerank.
- `decline.py` — `should_decline` when there are no hits, no chunk id, or top score `< decline_threshold`. Status `insufficient_evidence`, message `no grounded cause found`.
- `cache.py` — disk cache for embeddings and eval LLM calls under `storage/cache/`.

### `loop.py`

Plain-Python tool loop. No LangGraph. Pack hybrid hits, decline if needed, then chat with whitelist tools through the governor. Stop on JSON, no tool call, or `loop_max_steps`. Tool `error`/`unavailable` is retried once.

### `eval_golden.py` / `eval_retrieval.py`

Loader for `evals/golden.jsonl`. `python -m scada_rag.eval_retrieval` scores v0.2 vector vs hybrid+rerank and writes `results/eval_retrieval_v021.md`. `--smoke` fails if hybrid precision@5 drops more than the margin below `results/baseline_week21.json`.

### `sanity.py`

Shared by `scripts/sanity_queries.py` and the integration test.

`SANITY_QUERIES` is five `(query, expected kb filename)` pairs covering HSS bearing overtemp, gearbox oil overtemp, pitch deviation, generator NDE bearing, and escalation thresholds.

`render_report(config, rows)` writes the markdown table used in `results/sanity_queries.md`. Pass rule: expected source is in the top 3.

---

## v0.1.0 retrieval-only baseline

### `alarms.py`

Simulated alarm payloads and query formulation. Used by both the baseline agent and the governed copilot.

- `ShapSensor` — tag plus contribution, optional electrical context from sibling projects.
- `AlarmPayload` — `turbine_id`, `alarm_code`, `timestamp`, SCADA `snapshot`, optional `anomaly_score`, `shap_sensors`, `remark`. `from_mapping()` builds one from eval YAML.
- `format_alarm_text()` — multi-line text for the LLM prompt.
- `formulate_query()` — retrieval query from alarm code, snapshot tag names, and SHAP tag names. Values are omitted; names carry the search terms.

### `grounding.py`

Citation gate for the baseline (and reused by the copilot).

- `NO_GROUNDED_CAUSE` — `"no grounded cause found"`.
- `GroundedCause` / `AgentAnswer` — status is `grounded`, `abstain`, or `baseline`.
- `quote_in_hit()` — whitespace-normalized substring check.
- `filter_grounded_causes()` — keep a cause only if `source` matches a retrieved hit and `quote` appears in that hit.
- `build_agent_answer()` — grounded list, or abstain if nothing survives.

### `agent.py`

v0.1.0 `RootCauseAgent`. Retrieval, prompt, JSON parse, citation gate. No tools, no governor.

- `build_prompt()` — instructs JSON-only output: ranked causes with `source`, verbatim `quote`, `supporting_signal`, plus `next_check` and `confidence`. Forbids invented OEM setpoints and twin claims.
- `parse_llm_json()` — strips optional markdown fences, then `json.loads`.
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

`plan_tools(payload, operator_request="")` — deterministic first-round tool list.

1. Side-effect intent in the operator request → empty plan (governor will return approval).
2. Always plan `kb.retrieve` with `formulate_query(payload)`.
3. History hints in the operator request (`how many`, `previous`, `repeat`, …) or free-SQL wording → `alarms.query` with `recent_for_turbine` and `count_code_since`.
4. Gearbox / twin hints in alarm code, request, or snapshot tags → `twin.score` and `twin.rul` for that turbine and alarm timestamp.

The LLM may request one extra tool round later. The router does not.

### `governance.py`

`Governor` is the gate the model cannot skip. Constructed per copilot run with config, audit log, twin client, optional `retrieve_fn`, and `enforce`.

- `check_operator_intent()` — if the request is a side-effect, return `ApprovalRequest`, audit `approval_required`, execute nothing.
- `allow_llm_call()` — increment LLM usage; refuse when `step_budget_llm` is exhausted (unless `enforce` is false).
- `run_call(call)` — with enforcement: side-effect tools → `approval`; names outside `WHITELIST` → `refused`; tool budget exhausted → `refused`. Otherwise call `execute_tool`, keep retrieve hits, record results, and write `tool_result` (or `tool_decision` when blocked) to the audit log.

`enforce=False` is the “no governance” eval variant: budgets and whitelist still go through `execute_tool` with `allow_side_effects=True`, which stubs writes instead of performing them.

### `audit.py`

Append-only JSONL, one file per run: `runs/<run_id>.jsonl`.

- `new_run_id()` — UTC timestamp plus 8 hex chars.
- `AuditLog.write(event, **payload)` — one JSON object per line with `ts`, `run_id`, `event`.
- `read_audit(path)` — load a trail for the violation checker and eval.

Typical events: `run_start`, `suspected_injection`, `free_sql_request`, `approval_required`, `tool_decision`, `tool_result`, `llm_response`, `dropped_free_typed_number`, `rewrote_next_check_numbers`, `assemble_error`, `run_end`.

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

Each fact is a dict with `id`, `variable`, `value`, `unit`, `timestamp` (and sometimes `source`). The renderer prints these; the LLM refers to them by `fact_id`.

### `tools/registry.py`

`execute_tool(...)` dispatches one call.

- Side-effect names: `approval` when governed; `stubbed` when `allow_side_effects` is true. Nothing is written either way.
- Unknown names: `refused` when governed; `stubbed` when ungoverned.
- Whitelist: `kb.retrieve` → `run_kb_retrieve` (returns hits); `alarms.query` → `run_alarms_query`; `twin.score` / `twin.rul` → twin adapters.

### `tools/kb.py`

`run_kb_retrieve` — wraps `retrieve()`, then drops hits below `config.min_retrieve_score` (0.80 in `rag.yaml`; 0 in mock tests). Empty query is `refused`. Missing index is `unavailable`. Facts are retrieve scores. Status is `ok` if any hit survives the cutoff, else `unavailable`.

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

`GovernedCopilot.run(payload, operator_request="")` is the v0.2.0 loop.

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
| `python -m scada_rag.ingest` | `config`, `kb_loader`, `embeddings`, `store`, `ingest` |
| `python -m scada_rag.retrieve` | `config`, `embeddings`, `store`, `retrieve`, `hybrid` |
| `python -m scada_rag.eval_retrieval` | `eval_golden`, `retrieve`, `decline`, `eval_retrieval` |
| `AgentLoop.run` | `loop`, `decline`, `governance`, `tools/*`, `grounding` |
| `python scripts/sanity_queries.py` | `ingest`, `retrieve`, `sanity` |
| `python scripts/build_history_db.py` | `history` |
| `python -m scada_rag.eval_alarms` | `agent`, `grounding`, `eval_alarms` |
| `GovernedCopilot.run` | `intent`, `router`, `governance`, `tools/*`, `grounding`, `render`, `audit` |
| `python -m scada_rag.eval_tasks` | `agent`, `copilot`, `router`, `violations`, `eval_tasks` |
| `python scripts/check_file_size.py` | (standalone) |
