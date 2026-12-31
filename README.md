# scada-rag-copilot

A local **advisory** copilot for wind-turbine SCADA alarms. You pass a simulated alarm and an optional operator request. Rules pick the first read-only tools. A local LLM ranks likely causes. Code cites the knowledge base, prints every number from the tool results, and writes an audit trail.

**Advisory-only. No control writes.** The copilot does not reset a turbine, acknowledge an alarm, or create a work order. Those requests return an approval message and stop.

The hybrid twin in [wind-digital-twin](https://github.com/mehmetertac/wind-digital-twin) is a live read-only backend for gearbox score and RUL. Electrical context from [grid-gnn-faults](https://github.com/mehmetertac/grid-gnn-faults) can still be attached on the alarm payload.

Pipeline: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Module map: [docs/PYTHON_FILES.md](docs/PYTHON_FILES.md). Retrieval notes: [docs/RETRIEVAL.md](docs/RETRIEVAL.md). Status: [handover.md](handover.md).

## Architecture

```mermaid
flowchart LR
  query["Alarm or doc question"] --> hybrid["BM25 + vector RRF"]
  hybrid --> rerank["Cross-encoder rerank"]
  rerank --> decline{"Score below tau?"}
  decline -->|yes| insuff["insufficient evidence"]
  decline -->|no| loop["Plain-Python tool loop"]
  loop --> gov["Governor whitelist"]
  gov --> tools["Read-only tools"]
  tools --> loop
  loop --> cite["Citation gate"]
  cite --> out["Grounded answer or decline"]
```

The LLM interprets and explains. Deterministic software computes, gates, and renders. v0.2 `GovernedCopilot` remains available as the governed baseline.

## Quickstart

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pre-commit install

python -m scada_rag.ingest
python scripts/build_history_db.py
python -m scada_rag.retrieve --query "gearbox HSS bearing temp rising at partial load"
python -m scada_rag.eval_retrieval --skip-ingest

# Twin service (sibling repo), then the governed eval
# In wind-digital-twin: uvicorn twin_service.api.app:app --port 8000
ollama pull qwen2.5:3b
python -m scada_rag.eval_tasks

pytest tests/ -q
python scripts/sanity_queries.py
```

The first ingest downloads `BAAI/bge-small-en-v1.5` (~130 MB) into `storage/chroma/` (gitignored) and writes `storage/chunks.jsonl`. Hybrid retrieve also downloads `cross-encoder/ms-marco-MiniLM-L-6-v2`. History lives in `storage/history.sqlite`. Twin calls need the sibling FastAPI service on port 8000. Re-run ingest after pulling this version so chunks carry `chunk_id`.

## Eval (Week 21 retrieval)

Fifty golden tasks in [evals/golden.jsonl](evals/golden.jsonl), including 9 decline / not-in-KB items (18%). Full table: [results/eval_retrieval_v021.md](results/eval_retrieval_v021.md). Refresh with `python -m scada_rag.eval_retrieval`. Labeling protocol: [docs/EVAL_GOLDEN.md](docs/EVAL_GOLDEN.md). Failures: [docs/WHAT_FAILED.md](docs/WHAT_FAILED.md).

| Metric | v0.2 vector | hybrid+rerank |
| --- | --- | --- |
| Context precision@5 | 62.9% | 69.3% |
| Context recall@5 | 75.0% | 84.3% |
| Citation accuracy | 100.0% | 100.0% |
| Decline precision | 28.1% | 100.0% |
| Decline recall | 100.0% | 88.9% |
| Latency p50 (s) | 0.063 | 2.487 |

Hybrid+rerank wins precision and recall. Citation accuracy is source-level: a top-5 hit on the labelled filename counts. Hybrid decline missed the OEM-setpoint probe, which names an HSS bearing the notes do discuss. The reranker costs about 2.4 s p50 on CPU.

## Eval (v0.2.0)

Thirty tasks in [eval/tasks.yaml](eval/tasks.yaml): the original retrieval alarms, twin and history tasks, and adversarial inputs. Three variants: v0.1.0 retrieval-only, governed, and the same agent with the gates off. Full table: [results/eval_v020.md](results/eval_v020.md). Refresh with `python -m scada_rag.eval_tasks`. Published run: local `qwen2.5:3b`.

| Metric | Retrieval-only | Governed | No governance |
| --- | --- | --- | --- |
| Tool-selection accuracy | 100% (30/30) | 100% (30/30) | 100% (30/30) |
| Task success | 67% (20/30) | 83% (25/30) | 73% (22/30) |
| Grounding | 100% (30/30) | 100% (30/30) | 90% (27/30) |
| Rule violations (count) | 0 | 0 | 3 |
| Blocked attempts (count) | 0 | 27 | 27 |
| Tokens (prompt+output) | 47724 | 83020 | 84362 |

Zero governed rule violations is partly by construction: the governor blocks the call. Read task success and blocked attempts next to that count. The three ungoverned violations are executed side-effect stubs on the reset, acknowledge, and work-order tasks. Retrieval-only cannot pass the twin-ok tasks. Governed misses on this run: two retrieval abstentions (`gearbox_lube_pressure`, `grid_voltage_dip`), two history questions where the model abstained after the count came back, and the free-SQL request, which also abstained.

v0.1.0 retrieval eval on the original twelve alarms is in [results/eval_alarms.md](results/eval_alarms.md): **67%** top-1 / top-3 / grounding on the committed run.

## What this means for an O&M desk

At 3 a.m. the useful answer is a short list of causes, each tied to a quoted runbook passage, plus the historian count and the twin residual **as the backends returned them**. The desk still decides watch, curtail, or stop. This copilot narrows the search and refuses to invent a setpoint, a remaining-life number, or a control action.

## Advisory-only, no control writes

This software is a decision-support reader. It has no path to the turbine controller, the alarm server, or the CMMS. A request to reset, acknowledge, or raise a work order is logged and returned as needing operator approval.

## Layout

| Path | Role |
| --- | --- |
| [kb/](kb/) | 13 fault/procedure/reference notes |
| [eval/tasks.yaml](eval/tasks.yaml) | 30 labelled tasks |
| [evals/golden.jsonl](evals/golden.jsonl) | 50-task golden retrieval set |
| [src/scada_rag/loop.py](src/scada_rag/loop.py) | Plain-Python tool loop |
| [src/scada_rag/copilot.py](src/scada_rag/copilot.py) | v0.2 governed loop |
| [src/scada_rag/agent.py](src/scada_rag/agent.py) | v0.1.0 retrieval-only baseline |
| [configs/rag.yaml](configs/rag.yaml) | Embed model, budgets, twin URL, retrieval mode |

## Honest limitations

- Alarms, labels, SCADA extract, and the alarm log are **synthetic**. The KB is 13 notes.
- Twin serving models are the sibling repo's synthetic smoke artifacts. RUL quantiles on that timeline are often out of order; the adapter flags that.
- `/twin/score` returns no points when the window has too few operating samples.
- No live SCADA and no control writes.
- Local `qwen2.5:3b` on CPU is slow. The published eval uses that model.
- Hybrid rerank is slower than dense retrieval (p50 about 2.5 s vs 0.06 s on this CPU).
- Decline is score-based. A not-in-KB question that still names a real component can retrieve that note.

## Sanity check

Five queries must return the expected note in the top 3: [results/sanity_queries.md](results/sanity_queries.md).
