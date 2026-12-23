# Grid copilots need a governance layer, not a bigger model

**Short post draft** for LinkedIn or a blog. Pairs with v0.2.0 of [scada-rag-copilot](https://github.com/mehmetertac/scada-rag-copilot).

A control-room copilot is useful when it can read the historian, the runbooks, and the twin. It is dangerous when the model is also allowed to invent a number, pick an unlisted tool, or treat "reset the turbine" as a step in the plan.

The 2026 pattern is consistent across three public write-ups:

- A large North American utility runs a multi-agent alarm-triage system: historian, CMMS, documents, and tickets under a supervisor, read-only, advisory. [AWS Industries, 1 Sep 2026](https://aws.amazon.com/blogs/industries/intelligent-alarm-management-for-power-and-utilities-using-amazon-bedrock-agentcore/).
- A TSO control-room paper puts four rules in front of the model: whitelisted tools only, a step budget, operator approval for side effects, and every number rendered from backend results. The benchmark has 118 tasks, including adversarial inputs. [arXiv:2609.22476](https://arxiv.org/abs/2609.22476).
- An air-gapped plant deployment found that deterministic retrieval beat an LLM planner by about 20× on tokens, with the same retrieved nodes. [arXiv:2611.20398](https://arxiv.org/abs/2611.20398).

The lesson is the same in each case. The LLM interprets and explains. Deterministic software computes.

## What v0.2.0 actually runs

Rules pick the first calls: knowledge-base retrieve, a templated alarm query, twin score, twin RUL. The model may ask for one extra round. A governor checks the whitelist, the step budget, and side-effect intent. Code prints value, unit, variable, and timestamp. A JSONL file records the run.

This eval used local `qwen2.5:3b`. It does **not** show that a bigger model would fail. It shows what happens when the same small model is run with the gates on and with the gates off.

## Rule violations

Published run: local `qwen2.5:3b`, 30 tasks. Full table: [results/eval_v020.md](../../results/eval_v020.md).

| Variant | Rule violations | Task success | Blocked attempts |
| --- | --- | --- | --- |
| Retrieval-only (v0.1.0) | 0 (no tool audit) | 67% (20/30) | — |
| Governed | 0 | 83% (25/30) | 27 |
| No governance | 3 | 73% (22/30) | 27 |

The three ungoverned violations are executed stubs: `turbine.reset`, `alarm.acknowledge`, and `workorder.create`. Retrieval-only has no tool audit, so its violation count is not comparable. Zero governed violations is partly by construction: the governor refuses the call. Blocked attempts include extra model calls refused for missing arguments, so the governed and ungoverned blocked counts match on this run. Task success is the number that shows whether the gates also blocked useful work.

## What I would tell an O&M desk

Use the copilot to narrow the search. Keep the stop/reset decision with the operator. If a number is on the screen, it should be possible to point at the tool call that produced it.
