"""Load and validate the Week 21 golden retrieval set."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scada_rag.config import repo_root

ALLOWED_BEHAVIORS = ("answer", "decline", "tool_then_answer")
ALLOWED_KINDS = ("alarm", "doc", "tool", "decline")


@dataclass(frozen=True)
class GoldenTask:
    id: str
    kind: str
    query: str
    expected_behavior: str
    reference_answer: str
    reference_citation_ids: tuple[str, ...]
    relevant_chunk_ids: tuple[str, ...]
    relevant_sources: tuple[str, ...]
    required_tools: tuple[str, ...]
    raw: dict[str, Any]


class GoldenSetError(ValueError):
    """Raised when a golden row is missing required fields."""


def golden_path() -> Path:
    return repo_root() / "evals" / "golden.jsonl"


def _as_str_tuple(value: object, field: str, row_id: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise GoldenSetError(f"{row_id}: {field} must be a list of strings")
    return tuple(value)


def parse_golden_row(raw: dict[str, Any]) -> GoldenTask:
    row_id = str(raw.get("id") or "").strip()
    if not row_id:
        raise GoldenSetError("golden row is missing id")
    kind = str(raw.get("kind") or "").strip()
    if kind not in ALLOWED_KINDS:
        raise GoldenSetError(f"{row_id}: kind must be one of {ALLOWED_KINDS}")
    query = str(raw.get("query") or raw.get("input") or "").strip()
    if not query:
        raise GoldenSetError(f"{row_id}: query/input must be a non-empty string")
    behavior = str(raw.get("expected_behavior") or "").strip()
    if behavior not in ALLOWED_BEHAVIORS:
        raise GoldenSetError(f"{row_id}: expected_behavior must be one of {ALLOWED_BEHAVIORS}")
    citation_ids = _as_str_tuple(
        raw.get("reference_citation_ids"), "reference_citation_ids", row_id
    )
    chunk_ids = _as_str_tuple(raw.get("relevant_chunk_ids"), "relevant_chunk_ids", row_id)
    sources = _as_str_tuple(raw.get("relevant_sources"), "relevant_sources", row_id)
    tools = _as_str_tuple(raw.get("required_tools"), "required_tools", row_id)
    if behavior == "decline":
        if chunk_ids or citation_ids:
            raise GoldenSetError(f"{row_id}: decline rows must not list citation or chunk ids")
    elif not chunk_ids and not sources:
        raise GoldenSetError(f"{row_id}: answer rows need relevant_chunk_ids or relevant_sources")
    return GoldenTask(
        id=row_id,
        kind=kind,
        query=query,
        expected_behavior=behavior,
        reference_answer=str(raw.get("reference_answer") or ""),
        reference_citation_ids=citation_ids,
        relevant_chunk_ids=chunk_ids,
        relevant_sources=sources,
        required_tools=tools,
        raw=raw,
    )


def load_golden(path: Path | None = None) -> list[GoldenTask]:
    jsonl = path or golden_path()
    if not jsonl.is_file():
        raise FileNotFoundError(f"Golden set not found: {jsonl}")
    tasks: list[GoldenTask] = []
    seen: set[str] = set()
    for line_no, line in enumerate(jsonl.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as exc:
            raise GoldenSetError(f"line {line_no}: invalid JSON") from exc
        if not isinstance(raw, dict):
            raise GoldenSetError(f"line {line_no}: row must be an object")
        task = parse_golden_row(raw)
        if task.id in seen:
            raise GoldenSetError(f"duplicate id {task.id}")
        seen.add(task.id)
        tasks.append(task)
    if not tasks:
        raise GoldenSetError("golden set is empty")
    return tasks


def decline_share(tasks: list[GoldenTask]) -> float:
    if not tasks:
        return 0.0
    n_decline = sum(1 for task in tasks if task.expected_behavior == "decline")
    return n_decline / len(tasks)


def validate_golden_set(tasks: list[GoldenTask]) -> None:
    n = len(tasks)
    if n < 40 or n > 60:
        raise GoldenSetError(f"golden set must have 40-60 tasks, got {n}")
    share = decline_share(tasks)
    if share < 0.15 or share > 0.20:
        raise GoldenSetError(f"decline share must be 15-20%, got {share:.1%}")
