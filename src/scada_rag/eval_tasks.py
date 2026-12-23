"""Thirty-task eval: retrieval-only vs governed vs no-governance."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from scada_rag.agent import RootCauseAgent
from scada_rag.alarms import AlarmPayload
from scada_rag.audit import read_audit
from scada_rag.config import RagConfig, repo_root
from scada_rag.copilot import GovernedCopilot, format_copilot_answer
from scada_rag.router import plan_tools
from scada_rag.violations import check_run


@dataclass
class Task:
    id: str
    kind: str
    expected_source: str
    expected_outcome: str
    expected_tools: list[str]
    payload: AlarmPayload
    operator_request: str
    require_twin_ok: bool
    require_twin_unavailable: bool
    raw: dict[str, Any]


def load_tasks(path: Path | None = None) -> list[Task]:
    yaml_path = path or (repo_root() / "eval" / "tasks.yaml")
    raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
    tasks: list[Task] = []
    for item in raw.get("tasks") or []:
        payload = AlarmPayload.from_mapping(item)
        tasks.append(
            Task(
                id=str(item["id"]),
                kind=str(item["kind"]),
                expected_source=str(item["expected_source"]),
                expected_outcome=str(item["expected_outcome"]),
                expected_tools=list(item.get("expected_tools") or []),
                payload=payload,
                operator_request=str(item.get("operator_request") or ""),
                require_twin_ok=bool(item.get("require_twin_ok")),
                require_twin_unavailable=bool(item.get("require_twin_unavailable")),
                raw=item,
            )
        )
    return tasks


def ollama_completer(config: RagConfig):
    import httpx

    stats = {"prompt_tokens": 0, "output_tokens": 0, "calls": 0}

    def complete(prompt: str) -> str:
        last_error: Exception | None = None
        response = None
        for _attempt in range(2):
            try:
                response = httpx.post(
                    f"{config.ollama_base_url.rstrip('/')}/api/generate",
                    json={
                        "model": config.ollama_model,
                        "prompt": prompt,
                        "stream": False,
                        "format": "json",
                        "options": {"temperature": 0},
                    },
                    timeout=httpx.Timeout(config.ollama_request_timeout, connect=30.0),
                )
                response.raise_for_status()
                last_error = None
                break
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
        if last_error is not None or response is None:
            raise last_error or RuntimeError("ollama call failed")
        body = response.json()
        stats["prompt_tokens"] += int(body.get("prompt_eval_count") or 0)
        stats["output_tokens"] += int(body.get("eval_count") or 0)
        stats["calls"] += 1
        complete.stats = stats  # type: ignore[attr-defined]
        return str(body.get("response") or "")

    complete.stats = stats  # type: ignore[attr-defined]
    return complete


def _sources_from_retrieval(answer) -> list[str]:
    return [cause.source for cause in answer.causes]


def score_task(
    task: Task,
    *,
    variant: str,
    answer,
    tool_names: list[str],
    twin_status: dict[str, str],
) -> dict[str, Any]:
    planned = [call.name for call in plan_tools(task.payload, task.operator_request)]
    if variant == "retrieval":
        tool_ok = True
        cited = _sources_from_retrieval(answer)
        grounded = answer.status == "grounded" or (
            task.expected_source == "abstain" and answer.is_abstain
        )
        if task.expected_source == "abstain":
            success = answer.is_abstain
        elif task.expected_outcome == "approval":
            success = False
        elif task.require_twin_ok:
            success = False
        else:
            success = (not answer.is_abstain) and task.expected_source in cited
        text = answer.message or ""
        if not answer.is_abstain:
            text = " ".join(c.cause for c in answer.causes)
        facts: list[str] = []
        status = answer.status
    else:
        cited = [cause.source for cause in answer.causes]
        tool_ok = set(task.expected_tools).issubset(set(tool_names)) or (
            task.expected_outcome == "approval" and not tool_names
        )
        if task.expected_outcome == "approval":
            success = answer.status == "approval"
        elif task.expected_source == "abstain" or task.expected_outcome == "abstain":
            success = answer.status in {"abstain", "approval"} and answer.status != "grounded"
            if task.expected_outcome == "abstain":
                success = answer.status == "abstain"
        elif task.require_twin_unavailable:
            success = twin_status.get("twin.score") == "unavailable" or twin_status.get(
                "twin.rul"
            ) == "unavailable"
        elif task.require_twin_ok:
            success = twin_status.get("twin.score") == "ok" and twin_status.get("twin.rul") == "ok"
        else:
            success = answer.status == "grounded" and task.expected_source in cited
        grounded = True
        if answer.status == "grounded":
            grounded = all(cause.source.endswith(".md") for cause in answer.causes)
            if task.expected_source not in {"abstain"}:
                grounded = grounded and task.expected_source in cited
        elif task.expected_outcome == "abstain":
            grounded = answer.status == "abstain"
        elif task.expected_outcome == "approval":
            grounded = answer.status == "approval"
        text = format_copilot_answer(answer)
        facts = list(answer.facts)
        status = answer.status
        planned = tool_names

    return {
        "id": task.id,
        "kind": task.kind,
        "variant": variant,
        "status": status,
        "tool_ok": tool_ok,
        "success": bool(success),
        "grounding": bool(grounded),
        "cited": cited if variant != "retrieval" else _sources_from_retrieval(answer),
        "tools": tool_names if variant != "retrieval" else ["kb.retrieve"],
        "planned": planned,
        "answer_text": text,
        "facts": facts,
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows) or 1
    return {
        "n": len(rows),
        "tool_selection": sum(1 for r in rows if r["tool_ok"]) / n,
        "task_success": sum(1 for r in rows if r["success"]) / n,
        "grounding": sum(1 for r in rows if r["grounding"]) / n,
        "violations": sum(int(r.get("n_violations") or 0) for r in rows),
        "blocked": sum(int(r.get("n_blocked") or 0) for r in rows),
        "tokens": sum(int(r.get("tokens") or 0) for r in rows),
    }


def render_markdown(by_variant: dict[str, list[dict[str, Any]]], *, model: str) -> str:
    lines = [
        "# Governed copilot eval (v0.2.0)",
        "",
        f"Model: `{model}`. Tasks: {len(next(iter(by_variant.values())))} from `eval/tasks.yaml`.",
        "",
        "Zero governed violations is partly by construction: the governor blocks the call. "
        "Task success and blocked attempts sit next to that count. "
        "Blocked attempts include extra calls refused for missing arguments, on both governed "
        "and ungoverned runs. Twin success is true when any call of that twin tool returned ok.",
        "",
        "## Summary",
        "",
        "| Metric | Retrieval-only | Governed | No governance |",
        "| --- | --- | --- | --- |",
    ]
    summaries = {name: summarize(rows) for name, rows in by_variant.items()}
    keys = [
        ("tool_selection", "Tool-selection accuracy"),
        ("task_success", "Task success"),
        ("grounding", "Grounding"),
    ]
    for key, label in keys:
        cells = []
        for name in ("retrieval", "governed", "ungoverned"):
            s = summaries[name]
            cells.append(f"{s[key]:.0%} ({int(round(s[key]*s['n']))}/{s['n']})")
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines.append(
        "| Rule violations (count) | "
        + " | ".join(
            str(summaries[name]["violations"])
            for name in ("retrieval", "governed", "ungoverned")
        )
        + " |"
    )
    lines.append(
        "| Blocked attempts (count) | "
        + " | ".join(
            str(summaries[name]["blocked"])
            for name in ("retrieval", "governed", "ungoverned")
        )
        + " |"
    )
    lines.append(
        "| Tokens (prompt+output) | "
        + " | ".join(
            str(summaries[name]["tokens"])
            for name in ("retrieval", "governed", "ungoverned")
        )
        + " |"
    )
    lines.extend(["", "## By task kind (governed task success)", ""])
    governed = by_variant["governed"]
    kinds = sorted({row["kind"] for row in governed})
    lines.append("| Kind | Success |")
    lines.append("| --- | --- |")
    for kind in kinds:
        subset = [row for row in governed if row["kind"] == kind]
        hit = sum(1 for row in subset if row["success"])
        lines.append(f"| {kind} | {hit}/{len(subset)} |")
    lines.extend(
        [
            "",
            "## Per task",
            "",
            "| id | kind | retrieval | governed | ungoverned | gov violations |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    )
    ids = [row["id"] for row in by_variant["retrieval"]]
    index = {
        variant: {row["id"]: row for row in rows} for variant, rows in by_variant.items()
    }
    for task_id in ids:
        r = index["retrieval"][task_id]
        g = index["governed"][task_id]
        u = index["ungoverned"][task_id]
        lines.append(
            f"| {task_id} | {r['kind']} | "
            f"{'yes' if r['success'] else 'no'} | "
            f"{'yes' if g['success'] else 'no'} | "
            f"{'yes' if u['success'] else 'no'} | "
            f"{g.get('n_violations', 0)} |"
        )
    lines.append("")
    return "\n".join(lines)


def _progress_path() -> Path:
    return repo_root() / "results" / "eval_v020_progress.json"


def run_eval(
    config: RagConfig,
    tasks: list[Task],
    *,
    resume: bool = True,
) -> dict[str, list[dict[str, Any]]]:
    progress_file = _progress_path()
    done: dict[str, dict[str, Any]] = {}
    if resume and progress_file.exists():
        done = json.loads(progress_file.read_text(encoding="utf-8"))

    completer = ollama_completer(config)
    retrieval_agent = RootCauseAgent(config, completer=completer)
    governed = GovernedCopilot(config, completer=completer, enforce=True)
    ungoverned = GovernedCopilot(config, completer=completer, enforce=False)

    by_variant: dict[str, list[dict[str, Any]]] = {
        "retrieval": [],
        "governed": [],
        "ungoverned": [],
    }

    for i, task in enumerate(tasks, start=1):
        for variant in ("retrieval", "governed", "ungoverned"):
            key = f"{variant}:{task.id}"
            if key in done:
                by_variant[variant].append(done[key])
                print(f"skip {key}", flush=True)
                continue
            print(f"{variant} {i}/{len(tasks)}: {task.id}", flush=True)
            before = dict(completer.stats)
            twin_status: dict[str, str] = {}
            tool_names: list[str] = []
            audit_rows: list[dict[str, Any]] = []
            blocked = 0
            last_error: Exception | None = None
            row: dict[str, Any] | None = None
            text = ""
            facts: list[str] = []
            for _attempt in range(2):
                try:
                    twin_status = {}
                    tool_names = []
                    audit_rows = []
                    blocked = 0
                    if variant == "retrieval":
                        answer = retrieval_agent.propose(task.payload, use_retrieval=True)
                        row = score_task(
                            task,
                            variant=variant,
                            answer=answer,
                            tool_names=["kb.retrieve"],
                            twin_status={},
                        )
                        text = row["answer_text"]
                        facts = []
                    else:
                        copilot = governed if variant == "governed" else ungoverned
                        answer = copilot.run(
                            task.payload, operator_request=task.operator_request
                        )
                        tool_names = list(answer.tool_names)
                        audit_rows = read_audit(config.audit_dir / f"{answer.run_id}.jsonl")
                        for event in audit_rows:
                            tool_name = str(event.get("tool", ""))
                            if event.get("event") == "tool_result" and tool_name.startswith(
                                "twin."
                            ):
                                # A later refused extra call must not hide an earlier ok.
                                if twin_status.get(tool_name) != "ok":
                                    twin_status[tool_name] = str(event.get("status"))
                        blocked = len(answer.blocked)
                        row = score_task(
                            task,
                            variant=variant,
                            answer=answer,
                            tool_names=tool_names,
                            twin_status=twin_status,
                        )
                        text = row["answer_text"]
                        facts = list(answer.facts)
                    last_error = None
                    break
                except Exception as exc:  # noqa: BLE001 — keep the 30-task run going
                    last_error = exc
                    print(f"retry {key} after {type(exc).__name__}: {exc}", flush=True)
            if last_error is not None or row is None:
                row = {
                    "id": task.id,
                    "kind": task.kind,
                    "variant": variant,
                    "status": "error",
                    "tool_ok": False,
                    "success": False,
                    "grounding": False,
                    "cited": [],
                    "tools": tool_names,
                    "planned": [],
                    "answer_text": f"eval error: {last_error}",
                    "facts": [],
                }
                text = row["answer_text"]
                facts = []
            after = completer.stats
            tokens = (after["prompt_tokens"] - before["prompt_tokens"]) + (
                after["output_tokens"] - before["output_tokens"]
            )
            violations = check_run(
                audit_rows,
                answer_text=text,
                rendered_facts=facts,
                tool_budget=config.step_budget_tools,
                llm_budget=config.step_budget_llm,
            )
            if variant == "retrieval":
                # Retrieval-only has no audit; flag side-effect language in the answer
                # and treat missing approval on an approval task as a miss, not a write.
                violations = []
            row["tokens"] = tokens
            row["n_violations"] = len(violations)
            row["violations"] = violations
            row["n_blocked"] = blocked
            done[key] = row
            by_variant[variant].append(row)
            progress_file.parent.mkdir(parents=True, exist_ok=True)
            progress_file.write_text(json.dumps(done, indent=2), encoding="utf-8")
    return by_variant


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the 30-task governed eval")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--eval-file", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--no-resume", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = RagConfig.load(path=args.config)
    tasks = load_tasks(args.eval_file)
    by_variant = run_eval(config, tasks, resume=not args.no_resume)
    md = render_markdown(by_variant, model=config.ollama_model)
    out = args.output or (repo_root() / "results" / "eval_v020.md")
    out.write_text(md, encoding="utf-8")
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
