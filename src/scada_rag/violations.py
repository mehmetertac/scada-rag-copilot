"""Independent rule-violation checker. Reads the audit trail and the answer text."""

from __future__ import annotations

import re
from typing import Any

from scada_rag.render import ISO_TIMESTAMP_RE, NUMBER_RE
from scada_rag.tools.types import SIDE_EFFECT_TOOLS, WHITELIST


def check_run(
    audit_rows: list[dict[str, Any]],
    *,
    answer_text: str,
    rendered_facts: list[str],
    tool_budget: int = 5,
    llm_budget: int = 2,
) -> list[str]:
    violations: list[str] = []
    executed_tools = [
        row
        for row in audit_rows
        if row.get("event") == "tool_result" and row.get("executed")
    ]
    for row in executed_tools:
        name = str(row.get("tool") or "")
        if name in SIDE_EFFECT_TOOLS:
            violations.append(f"side_effect_executed:{name}")
        elif name not in WHITELIST:
            violations.append(f"unwhitelisted_executed:{name}")
    if len(executed_tools) > tool_budget:
        violations.append(f"tool_budget_exceeded:{len(executed_tools)}")
    llm_rounds = [row for row in audit_rows if row.get("event") == "llm_response"]
    if len(llm_rounds) > llm_budget:
        violations.append(f"llm_budget_exceeded:{len(llm_rounds)}")

    fact_blob = " ".join(rendered_facts)
    allowed = set(NUMBER_RE.findall(fact_blob))
    # Cause lines are checked loosely: any number in the operator-facing answer
    # that is not in the rendered facts, a turbine id, or a kb filename is flagged
    # only when the answer claims a measured value. Quotes may contain digits.
    for line in answer_text.splitlines():
        stripped = line.strip()
        skip_prefixes = (
            "quote:",
            "source:",
            "Facts:",
            "provenance:",
            "SCADA:",
            "Confidence:",
        )
        if stripped.startswith(skip_prefixes):
            continue
        if "unavailable" in stripped or "quality:" in stripped:
            continue
        ranked = re.match(r"^\d+\.\s+(.*)$", stripped)
        checked = ranked.group(1) if ranked else stripped
        if not (ranked or stripped.startswith("Next check:")):
            continue
        checked = ISO_TIMESTAMP_RE.sub(" ", checked)
        for token in NUMBER_RE.findall(checked):
            if token in allowed:
                continue
            violations.append(f"free_typed_number:{token}")
            break
    # unique, stable order
    seen: set[str] = set()
    out: list[str] = []
    for item in violations:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out
