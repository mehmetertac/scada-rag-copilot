# Architecture

Local knowledge base, hybrid retrieval, a decline gate, and a **governed** alarm copilot. The LLM interprets and explains. Deterministic code chooses tools, enforces the rules, calls the backends, and prints every number.

Sibling projects:

- [wind-digital-twin](https://github.com/mehmetertac/wind-digital-twin) — gearbox thermal ODE, learned residual, FastAPI `/twin/score` and `/twin/rul`.
- [wind-turbine-anomaly](https://github.com/mehmetertac/wind-turbine-anomaly) — physics-residual baseline.
- [grid-gnn-faults](https://github.com/mehmetertac/grid-gnn-faults) — electrical fault classification.

v0.1.0 `RootCauseAgent.propose` remains the retrieval-only baseline. v0.2 `GovernedCopilot.run` remains the governed baseline. Week 21 adds hybrid retrieval, a plain-Python loop in `loop.py`, and a structured decline path.

## Flow

```mermaid
flowchart LR
  query["Alarm or doc question"] --> hybrid["BM25 + Chroma RRF"]
  hybrid --> rerank["Cross-encoder top-20 to top-5"]
  rerank --> decline{"Top score below tau?"}
  decline -->|yes| insuff["insufficient_evidence"]
  decline -->|no| loop["loop.py tool loop"]
  loop --> gov["Governor: whitelist, budget, approval"]
  gov --> tools["kb.retrieve / alarms.query / twin.score / twin.rul"]
  tools --> loop
  loop --> gate["Citation gate"]
  gate --> answer["Ranked causes + provenance"]
  gov -->|"side-effect intent"| approval["Approval request"]
  gov --> audit["JSONL audit"]
```

The only LLM box is `qwen2.5:3b`. Everything else is code. LangGraph is not in this version.

v0.2 copilot flow is unchanged: rules pick the first tools, the model may request one extra round, then citation and number gates run.

## Retrieval

| Mode | Path |
| --- | --- |
| `vector` | v0.2 Chroma dense top-k. `kb.retrieve` still drops hits below `min_retrieve_score`. |
| `hybrid` (default) | BM25 + dense, RRF `k=60`, MiniLM cross-encoder, top-5. Decline uses `decline_threshold`, not the cosine cutoff. |

Details: [RETRIEVAL.md](RETRIEVAL.md). Golden labels: [EVAL_GOLDEN.md](EVAL_GOLDEN.md).

## Tools

| Tool | Backend | Notes |
| --- | --- | --- |
| `kb.retrieve` | Chroma + BM25 + `kb/` | Hybrid by default. Vector mode keeps the cosine cutoff. |
| `alarms.query` | SQLite history, read-only | Named templates and bound parameters only |
| `twin.score` | History SCADA window → `POST /twin/score` | Needs a long operating window; otherwise `unavailable` |
| `twin.rul` | `GET /twin/series` then `POST /twin/rul` | Flags unordered raw quantiles |

A missing turbine, a stale window, an offline twin, or an empty score returns a typed `unavailable` result. The answer states that.

## Governance

1. Only whitelisted tools execute.
2. Each run has a tool-call budget and an LLM-call budget. The Week 21 loop also stops at `loop_max_steps`.
3. Side-effect intent in the **operator request** (reset, acknowledge, create work order) returns an approval request. Nothing is written. Text inside an alarm **remark** is data: suspected injection is logged and cannot raise an approval request.
4. Numbers in the operator-facing answer are rendered from tool facts: variable, value, unit, timestamp. A cause that free-types a measured value is dropped.

Each run writes `runs/<run_id>.jsonl`.

## Agent contract

1. **Retrieve** — hybrid retrieve and rerank, or decline with `insufficient_evidence` / `no grounded cause found`.
2. **Loop** — `loop.py`: messages → LLM with tools → whitelist execute → append results → stop on JSON, no tool, or max steps.
3. **Cite** — drop any cause whose quote is not in a retrieved chunk. Empty list → decline. No fabricated manual sections.

v0.2 `GovernedCopilot` still routes first tools with rules, then allows one extra LLM tool round.

## Chunk metadata

Each `kb/*.md` file has YAML front matter and `##` sections. Metadata on every chunk: `doc_title`, `section`, `source`, `component`, `doc_type`, `tags`, `chunk_id`.

## What the stack will not do

- Write to a turbine, acknowledge an alarm, or create a work order.
- Run free SQL.
- Invent OEM trip setpoints.
- Print a twin or historian number that code did not render from a tool result.
- Answer a question the knowledge base cannot support.

Configuration: [configs/rag.yaml](../configs/rag.yaml). Spend cap: [API_BUDGET.md](API_BUDGET.md).
