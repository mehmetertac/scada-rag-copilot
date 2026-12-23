"""Render numbers from tool facts. Drop LLM claims that free-type digits."""

from __future__ import annotations

import re
from typing import Any

NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])\d+(?:\.\d+)?")
ISO_TIMESTAMP_RE = re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}:\d{2}Z?)?")


def render_fact(fact: dict[str, Any]) -> str:
    unit = str(fact.get("unit") or "").strip()
    stamp = str(fact.get("timestamp") or "").strip()
    piece = f"{fact.get('variable')} = {fact.get('value')}"
    if unit:
        piece += f" {unit}"
    if stamp:
        piece += f" at {stamp}"
    return piece


def facts_by_id(results: list[Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for result in results:
        for fact in result.facts:
            out[str(fact["id"])] = fact
    return out


def _ref_key(ref: Any) -> str:
    if isinstance(ref, str):
        return ref.strip()
    if isinstance(ref, dict):
        return str(ref.get("fact_id") or ref.get("id") or "").strip()
    return ""


def render_refs(refs: list[Any], catalog: dict[str, dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for ref in refs:
        fact = catalog.get(_ref_key(ref))
        if fact is None:
            continue
        lines.append(render_fact(fact))
    return lines


def allowed_number_blobs(quote: str, rendered: list[str], snapshot: dict[str, Any]) -> str:
    parts = [quote, *rendered]
    for value in snapshot.values():
        parts.append(str(value))
    return " ".join(parts)


def free_typed_numbers(text: str, allowed_blob: str) -> list[str]:
    found: list[str] = []
    allowed = set(NUMBER_RE.findall(allowed_blob or ""))
    for token in NUMBER_RE.findall(text or ""):
        if token not in allowed:
            found.append(token)
    return found


def collect_answer_facts(results: list[Any]) -> list[str]:
    lines: list[str] = []
    for result in results:
        if result.status != "ok":
            if result.status == "unavailable":
                lines.append(f"{result.name} unavailable: {result.message}")
            continue
        for fact in result.facts:
            lines.append(render_fact(fact))
        flags = (result.data or {}).get("quality_flags") or {}
        if flags.get("quantile_crossing"):
            lines.append(
                f"{result.name} quality: raw RUL quantiles were out of order "
                "before the API sorted them"
            )
        if flags.get("threshold_rarely_quiet"):
            lines.append(
                f"{result.name} quality: anomaly score is above threshold on most demo days"
            )
    return lines
