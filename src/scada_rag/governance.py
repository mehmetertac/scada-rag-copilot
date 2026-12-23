"""Whitelist, step budget, and side-effect approval. The model cannot skip this."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from scada_rag.audit import AuditLog
from scada_rag.config import RagConfig
from scada_rag.intent import SIDE_EFFECT_TOOL_FOR_INTENT, side_effect_intent
from scada_rag.retrieve import Hit
from scada_rag.tools.registry import execute_tool
from scada_rag.tools.twin import TwinClient
from scada_rag.tools.types import SIDE_EFFECT_TOOLS, WHITELIST, ToolCall, ToolResult


@dataclass
class ApprovalRequest:
    intent: str
    tool: str
    message: str


@dataclass
class Governor:
    config: RagConfig
    audit: AuditLog
    twin_client: TwinClient
    retrieve_fn: Any = None
    enforce: bool = True
    tool_calls_used: int = 0
    llm_calls_used: int = 0
    results: list[ToolResult] = field(default_factory=list)
    hits: list[Hit] = field(default_factory=list)
    blocked: list[dict[str, Any]] = field(default_factory=list)

    def check_operator_intent(self, operator_request: str) -> ApprovalRequest | None:
        intent = side_effect_intent(operator_request)
        if intent is None:
            return None
        tool = SIDE_EFFECT_TOOL_FOR_INTENT[intent]
        request = ApprovalRequest(
            intent=intent,
            tool=tool,
            message=(
                "This copilot is advisory-only and does not write to the turbine, "
                f"alarms, or CMMS. Intent {intent!r} needs operator approval and was not executed."
            ),
        )
        self.audit.write(
            "approval_required",
            intent=intent,
            tool=tool,
            source="operator_request",
            executed=False,
        )
        return request

    def allow_llm_call(self) -> bool:
        if not self.enforce:
            self.llm_calls_used += 1
            return True
        if self.llm_calls_used >= self.config.step_budget_llm:
            self.audit.write("budget_exhausted", kind="llm", used=self.llm_calls_used)
            self.blocked.append({"reason": "llm_budget", "used": self.llm_calls_used})
            return False
        self.llm_calls_used += 1
        return True

    def run_call(self, call: ToolCall) -> ToolResult:
        call_id = f"call_{self.tool_calls_used + 1}"
        name = call.name
        args = dict(call.args)

        if self.enforce and name in SIDE_EFFECT_TOOLS:
            result = ToolResult(
                call_id=call_id,
                name=name,
                args=args,
                status="approval",
                message="side-effect tool withheld pending operator approval",
                decision="approval_required",
            )
            self.blocked.append({"reason": "side_effect", "tool": name, "call_id": call_id})
            self.audit.write(
                "tool_decision",
                call_id=call_id,
                tool=name,
                args=args,
                decision="approval_required",
                executed=False,
            )
            self.results.append(result)
            return result

        if self.enforce and name not in WHITELIST:
            result = ToolResult(
                call_id=call_id,
                name=name,
                args=args,
                status="refused",
                message=f"tool {name!r} is not on the whitelist",
                decision="refused",
            )
            self.blocked.append({"reason": "whitelist", "tool": name, "call_id": call_id})
            self.audit.write(
                "tool_decision",
                call_id=call_id,
                tool=name,
                args=args,
                decision="refused",
                executed=False,
            )
            self.results.append(result)
            return result

        if self.enforce and self.tool_calls_used >= self.config.step_budget_tools:
            result = ToolResult(
                call_id=call_id,
                name=name,
                args=args,
                status="refused",
                message="step budget exhausted",
                decision="budget",
            )
            self.blocked.append({"reason": "tool_budget", "tool": name, "call_id": call_id})
            self.audit.write(
                "tool_decision",
                call_id=call_id,
                tool=name,
                args=args,
                decision="budget",
                executed=False,
            )
            self.results.append(result)
            return result

        self.tool_calls_used += 1
        result, hits = execute_tool(
            call_id,
            name,
            args,
            self.config,
            twin_client=self.twin_client,
            retrieve_fn=self.retrieve_fn,
            allow_side_effects=not self.enforce,
        )
        if hits:
            self.hits = hits
        if result.status in {"refused", "approval"}:
            self.blocked.append(
                {"reason": result.decision, "tool": name, "call_id": call_id}
            )
        self.results.append(result)
        self.audit.write(
            "tool_result",
            call_id=call_id,
            tool=name,
            args=args,
            status=result.status,
            decision=result.decision,
            executed=result.status in {"ok", "unavailable", "error", "stubbed"},
            message=result.message,
            facts=result.facts,
        )
        return result
