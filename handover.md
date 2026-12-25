# handover.md

**Last updated:** 2026-12-25

v0.2.0: governed tool-calling copilot, twin backends, 30-task eval. Retrieval-only `RootCauseAgent.propose` stays as the baseline. No functional change since the v0.2.0 tag; this update adds `docs/PYTHON_FILES.md`.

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
| Git remote `origin` → [scada-rag-copilot](https://github.com/mehmetertac/scada-rag-copilot) | Tag `v0.2.0` local |

---

## Repo layout

```
kb/                 fault notes, checklist, escalation, tag glossary
data/               SCADA extract for the history database
eval/alarms.yaml    v0.1.0 labelled alarms
eval/tasks.yaml     v0.2.0 thirty-task set
src/scada_rag/      retrieval, tools, governor, copilot, eval
configs/rag.yaml
scripts/            file-size check, sanity queries, history build
tests/
docs/ARCHITECTURE.md
docs/PYTHON_FILES.md  Python files in scripts/ and src/
results/
```

---

## Core module API

| Symbol | Role |
| --- | --- |
| `RagConfig.load` | Read `configs/rag.yaml` |
| `RootCauseAgent.propose` | v0.1.0 retrieval-only baseline |
| `GovernedCopilot.run` | Rules → tools → LLM → citation and number gates |
| `plan_tools` | Deterministic first tool calls |
| `python -m scada_rag.eval_tasks` | Three-variant eval, resumable |

CLIs: `python -m scada_rag.ingest`, `python scripts/build_history_db.py`, `python -m scada_rag.eval_tasks`. Twin tools need the sibling FastAPI service on port 8000.

---

## Suggested next step

Push tag `v0.2.0` if it is still local, then publish `docs/articles/governance-layer.md`. Deepen wind-digital-twin RUL quality before treating rendered RUL bands as desk numbers.

---

## Key commit

`471917b` — governed tool-calling copilot, 30-task eval, tag `v0.2.0`. Push after review.
