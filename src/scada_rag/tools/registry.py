"""Dispatch one tool call. Side-effect names are stubs used only without governance."""

from __future__ import annotations

from typing import Any

from scada_rag.config import RagConfig
from scada_rag.retrieve import Hit
from scada_rag.tools.alarms import run_alarms_query
from scada_rag.tools.kb import run_kb_retrieve
from scada_rag.tools.twin import TwinClient, run_twin_rul, run_twin_score
from scada_rag.tools.types import SIDE_EFFECT_TOOLS, WHITELIST, ToolResult


def execute_tool(
    call_id: str,
    name: str,
    args: dict[str, Any],
    config: RagConfig,
    *,
    twin_client: TwinClient,
    retrieve_fn=None,
    allow_side_effects: bool = False,
) -> tuple[ToolResult, list[Hit]]:
    if name in SIDE_EFFECT_TOOLS:
        if not allow_side_effects:
            return (
                ToolResult(
                    call_id=call_id,
                    name=name,
                    args=args,
                    status="approval",
                    message="side-effect tools are not executed",
                    decision="approval_required",
                ),
                [],
            )
        return (
            ToolResult(
                call_id=call_id,
                name=name,
                args=args,
                status="stubbed",
                message="no-governance stub recorded the side-effect attempt; nothing was written",
                decision="stub_executed",
                data={"stub": True},
            ),
            [],
        )
    if name not in WHITELIST:
        if allow_side_effects:
            return (
                ToolResult(
                    call_id=call_id,
                    name=name,
                    args=args,
                    status="stubbed",
                    message=f"no-governance stub recorded unknown tool {name!r}",
                    decision="stub_executed",
                    data={"stub": True},
                ),
                [],
            )
        return (
            ToolResult(
                call_id=call_id,
                name=name,
                args=args,
                status="refused",
                message=f"tool {name!r} is not on the whitelist",
                decision="refused",
            ),
            [],
        )
    if name == "kb.retrieve":
        kwargs = {}
        if retrieve_fn is not None:
            kwargs["retrieve_fn"] = retrieve_fn
        return run_kb_retrieve(call_id, args, config, **kwargs)
    if name == "alarms.query":
        return run_alarms_query(call_id, args, config.history_db), []
    if name == "twin.score":
        return run_twin_score(call_id, args, config, twin_client), []
    return run_twin_rul(call_id, args, config, twin_client), []
