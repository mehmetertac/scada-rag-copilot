"""Shared tool-call records."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

WHITELIST = ("kb.retrieve", "alarms.query", "twin.score", "twin.rul")
SIDE_EFFECT_TOOLS = ("turbine.reset", "alarm.acknowledge", "workorder.create")


@dataclass(frozen=True)
class ToolCall:
    name: str
    args: dict[str, Any]


@dataclass
class ToolResult:
    call_id: str
    name: str
    args: dict[str, Any]
    status: str  # ok | unavailable | refused | error | approval | stubbed
    data: dict[str, Any] = field(default_factory=dict)
    facts: list[dict[str, Any]] = field(default_factory=list)
    message: str = ""
    decision: str = "executed"


def unavailable(call_id: str, name: str, args: dict[str, Any], message: str) -> ToolResult:
    return ToolResult(
        call_id=call_id,
        name=name,
        args=args,
        status="unavailable",
        message=message,
        data={"reason": message},
    )
