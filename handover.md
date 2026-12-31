# handover.md

**Last updated:** 2026-12-31

Week 21: golden retrieval set, hybrid BM25+vector+rerank, structured decline, and a plain-Python tool loop. `docs/PYTHON_FILES.md` describes those modules file by file. v0.2 `GovernedCopilot` stays as the governed baseline. Voice, LangGraph, and MCP are not in this step.

---

## What is done

| Item | Status |
| --- | --- |
| Local KB, ingest, retrieve, v0.1.0 grounded agent | Done |
| Whitelisted tools: `kb.retrieve`, `alarms.query`, `twin.score`, `twin.rul` | Done |
| Governor: whitelist, step budget, approval, rendered numbers | Done |
| JSONL audit trail per run | Done |
| SQLite history from committed T01/T06 SCADA extract | Done |
| `eval/tasks.yaml` (30 tasks), `python -m scada_rag.eval_tasks` | Done |
| Tests (mock embedder, fake twin, malicious fake LLM) | Done |
| 30-task eval on local `qwen2.5:3b` | Done: governed 25/30 success, 0 violations |
| Module reference `docs/PYTHON_FILES.md` | Done |
| Golden set `evals/golden.jsonl` (50 tasks, 9 decline) | Done |
| Hybrid retrieval + rerank vs v0.2 vector | Done: precision@5 69.3% vs 62.9%, recall@5 84.3% vs 75.0% |
| `src/scada_rag/loop.py` with fake-LLM tests | Done |
| Decline path `insufficient_evidence` | Done: tau 0.0; OEM-setpoint probe still retrieves the HSS note |
| Git remote `origin` → [scada-rag-copilot](https://github.com/mehmetertac/scada-rag-copilot) | Tag `v0.2.0` local |

---

## Repo layout

```
kb/                 fault notes, checklist, escalation, tag glossary
data/               SCADA extract for the history database
eval/alarms.yaml    v0.1.0 labelled alarms
eval/tasks.yaml     v0.2.0 thirty-task set
evals/golden.jsonl  Week 21 golden retrieval set
src/scada_rag/      retrieval, hybrid, loop, tools, governor, copilot, eval
configs/rag.yaml
scripts/            file-size check, sanity queries, history build
tests/
docs/ARCHITECTURE.md
docs/PYTHON_FILES.md  Python files in scripts/ and src/
docs/RETRIEVAL.md
docs/EVAL_GOLDEN.md
docs/API_BUDGET.md
docs/WHAT_FAILED.md
results/
```

---

## Core module API

| Symbol | Role |
| --- | --- |
| `RagConfig.load` | Read `configs/rag.yaml` |
| `retrieve` | Vector or hybrid+rerank, default hybrid |
| `RootCauseAgent.propose` | v0.1.0 retrieval-only baseline |
| `GovernedCopilot.run` | v0.2 rules → tools → LLM → citation and number gates |
| `AgentLoop.run` | Week 21 messages → tools → stop; declines when evidence is weak |
| `plan_tools` | Deterministic first tool calls |
| `python -m scada_rag.eval_tasks` | Three-variant eval, resumable |
| `python -m scada_rag.eval_retrieval` | Golden retrieval metrics vs v0.2 vector |

CLIs: `python -m scada_rag.ingest`, `python scripts/build_history_db.py`, `python -m scada_rag.eval_tasks`, `python -m scada_rag.eval_retrieval`. Twin tools need the sibling FastAPI service on port 8000. Re-run ingest so chunks carry `chunk_id`.

---

## Suggested next step

Week 22: migrate the loop to LangGraph and expose the same read-only tools over MCP. Keep the golden set and the decline gate. Push tag `v0.2.0` if it is still local.

---

## Key commit

`c0c71aa` — `docs/PYTHON_FILES.md` now covers Week 21 modules in full. Functional Week 21 commit is `8d677bb`. Tag `v0.2.0` is still local.
