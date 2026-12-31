# AGENT.md — rules for AI agents

Guidance for agents working in **scada-rag-copilot**. Read this file first, then follow the linked docs.

---

## Documentation map

| Doc | Purpose |
| --- | --- |
| [README.md](README.md) | Setup, governed copilot, eval table, limitations |
| [handover.md](handover.md) | Status, layout, module API, next step |
| [CHANGELOG.md](CHANGELOG.md) | Release notes |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | LLM vs deterministic boxes, tools, governance |
| [docs/PYTHON_FILES.md](docs/PYTHON_FILES.md) | What each `.py` file in `scripts/` and `src/` does |
| [configs/rag.yaml](configs/rag.yaml) | Embed model, twin URL, budgets, retrieve cutoff |
| [kb/](kb/) | Fault-mode notes, checklist, escalation, EDP tag glossary |
| [src/scada_rag/](src/scada_rag/) | Retrieval, hybrid rerank, tools, governor, loop, copilot, eval |
| [tests/](tests/) | Unit tests (mock embeddings, fake twin), CLI smoke |
| [eval/alarms.yaml](eval/alarms.yaml) | v0.1.0 labelled alarms |
| [eval/tasks.yaml](eval/tasks.yaml) | v0.2.0 thirty-task set |
| [evals/golden.jsonl](evals/golden.jsonl) | Week 21 golden retrieval set, including decline rows |
| [docs/RETRIEVAL.md](docs/RETRIEVAL.md) | Hybrid retrieval, RRF, rerank, decline threshold |
| [docs/API_BUDGET.md](docs/API_BUDGET.md) | Local weekly cap and cache directories |
| [wind-digital-twin](https://github.com/mehmetertac/wind-digital-twin) | Gearbox thermal twin. Call `/twin/score` and `/twin/rul` through the whitelist |

Headline contract: every ranked cause must cite a retrieved chunk or the agent abstains. Numbers come from tool results. The copilot is advisory-only and never writes to the turbine.

---

## Rules

### 1. File size limit

- **No file should exceed 1,000 lines.**
- If a file approaches or exceeds that limit, **stop and suggest a refactor** before adding more code.
- Pre-commit runs [`scripts/check_file_size.py`](scripts/check_file_size.py).

### 2. Documentation before every push

- **Update documentation before every push** to the repository.
- At minimum, check [README.md](README.md), [handover.md](handover.md), and [CHANGELOG.md](CHANGELOG.md).
- If retrieval behavior or the knowledge base changes, update [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) or the affected `kb/` note.

### 2a. Update handover.md on every push (required)

- Refresh **Last updated**, **What is done**, **Repo layout**, **Core module API**, **Suggested next step**, and **Key commit** on each push.
- If nothing functional changed, still bump **Last updated** and note "no functional change."

### 3. Tests — always, at least minimal

- **Always create at least minimal unit tests**, even for small changes.
- Unit tests use `--embed-mode mock`, a temporary Chroma directory, and a fake twin client. They must not download a model.
- Live twin tests skip when `http://127.0.0.1:8000/health` is down.

### 4. Run tests before commit or push

```powershell
pytest tests/ -q
python scripts/check_file_size.py
```

### 5. Keep reading in-repo docs

- Do not guess the pipeline from memory. Use [handover.md](handover.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- Do not invent OEM trip setpoints in `kb/`. Label site-practice numbers as examples and point at the alarm manual.
- Do not add a write tool. Side-effect intent returns an approval request.

---

## Quick checklist (before push)

- [ ] No file > 1,000 lines (or a refactor proposed)
- [ ] [README.md](README.md) updated if behavior or layout changed
- [ ] [handover.md](handover.md) updated (required on every push)
- [ ] [CHANGELOG.md](CHANGELOG.md) updated
- [ ] New or changed logic has tests in [tests/](tests/)
- [ ] `pytest tests/ -q` passes
- [ ] `python scripts/check_file_size.py` passes
