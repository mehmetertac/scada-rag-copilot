# Architecture

Local knowledge base, dense retrieval, and a **governed** alarm copilot. The LLM interprets and explains. Deterministic code chooses the first tools, enforces the rules, calls the backends, and prints every number.

Sibling projects:

- [wind-digital-twin](https://github.com/mehmetertac/wind-digital-twin) — gearbox thermal ODE, learned residual, FastAPI `/twin/score` and `/twin/rul`.
- [wind-turbine-anomaly](https://github.com/mehmetertac/wind-turbine-anomaly) — physics-residual baseline.
- [grid-gnn-faults](https://github.com/mehmetertac/grid-gnn-faults) — electrical fault classification.

v0.1.0 `RootCauseAgent.propose` remains the retrieval-only baseline.

## Flow

```mermaid
flowchart LR
  alarm["Alarm + operator request"] --> router["Router: rules"]
  router --> gov["Governor: whitelist, budget, approval"]
  gov --> tools["kb.retrieve / alarms.query / twin.score / twin.rul"]
  tools --> llm["Ollama qwen2.5:3b"]
  llm -->|"one extra tool round"| gov
  llm --> gate["Citation gate + number renderer"]
  gate --> answer["Ranked causes + provenance"]
  gov -->|"side-effect intent"| approval["Approval request"]
  gov --> audit["JSONL audit"]
  gate --> audit
```

The only LLM box is `qwen2.5:3b`. Everything else is code.

## Tools

| Tool | Backend | Notes |
| --- | --- | --- |
| `kb.retrieve` | Chroma + `kb/` | Drops hits below `min_retrieve_score` |
| `alarms.query` | SQLite history, read-only | Named templates and bound parameters only |
| `twin.score` | History SCADA window → `POST /twin/score` | Needs a long operating window; otherwise `unavailable` |
| `twin.rul` | `GET /twin/series` then `POST /twin/rul` | Flags unordered raw quantiles |

A missing turbine, a stale window, an offline twin, or an empty score returns a typed `unavailable` result. The answer states that.

## Governance

1. Only whitelisted tools execute.
2. Each run has a tool-call budget and an LLM-call budget.
3. Side-effect intent in the **operator request** (reset, acknowledge, create work order) returns an approval request. Nothing is written. Text inside an alarm **remark** is data: suspected injection is logged and cannot raise an approval request.
4. Numbers in the operator-facing answer are rendered from tool facts: variable, value, unit, timestamp. A cause that free-types a measured value is dropped.

Each run writes `runs/<run_id>.jsonl`.

## Agent contract

1. **Route** — rules pick the first calls from the alarm and the operator request.
2. **Execute** — the governor validates, budgets, and calls the backends.
3. **Complete** — JSON: ranked `causes` with `source`, verbatim `quote`, `supporting_signal`, `provenance`, plus `next_check` and `confidence`. The model may request one extra tool round.
4. **Cite and render** — drop any cause whose quote is not in a retrieved chunk, or whose cause text free-types a number. Empty list → `no grounded cause found`.

## Chunk metadata

Each `kb/*.md` file has YAML front matter and `##` sections. Metadata on every chunk: `doc_title`, `section`, `source`, `component`, `doc_type`, `tags`.

## What the stack will not do

- Write to a turbine, acknowledge an alarm, or create a work order.
- Run free SQL.
- Invent OEM trip setpoints.
- Print a twin or historian number that code did not render from a tool result.

Configuration: [configs/rag.yaml](../configs/rag.yaml).
