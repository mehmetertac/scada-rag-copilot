# Day 150 inventory

**Date:** 2026-12-23

Interview outcomes to date: **not recorded in the repos**. Fill this section from your own notes.

## Energy repos

| Repo | Tag / last state | Notes |
| --- | --- | --- |
| energy-ts-fundamentals | no tag; last commit 2026-05-13 | Week 1 load forecasting course |
| energy-feature-pipeline | no tag | Week 2 NWP/ERA5 joins |
| wind-quantile-forecast | v0.1.0 | Day-ahead wind quantiles |
| dl-vs-gbm-energy | no tag; last commit 2026-12-19 | LightGBM vs deep load models |
| multi-site-solar-hierarchy | v0.1.0 | TFT + MinT |
| wind-turbine-anomaly | v0.1.0 | Physics-residual baseline |
| battery-spo-rl | v1.0.0 tag; later v1.1 work on main | SPO vs MAE regret |
| energy-forecasting-service | v1.3.0 | Serving, cloud, Databricks |
| energy-causal-conformal | v0.1.0 | Conformal + synthetic control |
| wind-digital-twin | v1.0.1 | Hybrid gearbox twin + FastAPI |
| grid-gnn-faults | v0.1.0 | RUL labels + IEEE 39-bus GCN |
| scada-rag-copilot | v0.2.0 local | Governed alarm copilot |

## Articles

| Piece | Where | Status |
| --- | --- | --- |
| From the turbine floor to the model | wind-digital-twin `docs/from-the-turbine-floor.md` | Published in-repo |
| Decision-focused learning | battery-spo-rl `docs/decision-focused-learning.md` | In-repo |
| Production loop / weather share | energy-forecasting-service `docs/articles/` | Drafts |
| Grid copilots need a governance layer | scada-rag-copilot `docs/articles/governance-layer.md` | Draft with eval table; you publish |

## Skills I can defend

These are my proposed ratings. Confirm or change them.

| Skill | Defend? | Why |
| --- | --- | --- |
| Probabilistic forecasting and calibration | yes | Quantile wind, solar serving, conformal |
| Decision-focused battery dispatch | yes | SPO regret table |
| Hybrid gearbox twin and FastAPI serving | partly | Synthetic EDP serving models; CARE gearbox-only score stayed 0 |
| Grounded RAG with a citation gate | yes | v0.1.0 agent and eval |
| Tool-calling with a governance layer | partly | v0.2.0 eval: governed 25/30 success, 0 violations; ungoverned 3 side-effect stubs |
| Grid GNN fault localization | partly | GCN lost to MLP on the shipped table |
| Cloud / Databricks production | partly | Code shipped; public URL and workspace screenshots were still yours to finish |
| Bayesian / GP depth | no | One interview appendix notebook |

## Interview outcomes to date

- *(blank — send the list)*
