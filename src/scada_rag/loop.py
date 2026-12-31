"""Plain-Python tool loop. No LangGraph. The governor still owns the whitelist."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from scada_rag.agent import parse_llm_json
from scada_rag.alarms import AlarmPayload, format_alarm_text, formulate_query
from scada_rag.audit import AuditLog, new_run_id
from scada_rag.cache import LlmCache, cached_complete
from scada_rag.config import RagConfig
from scada_rag.decline import INSUFFICIENT_EVIDENCE, should_decline
from scada_rag.governance import Governor
from scada_rag.grounding import NO_GROUNDED_CAUSE, filter_grounded_causes
from scada_rag.retrieve import Hit, retrieve
from scada_rag.tools.twin import HttpTwinClient, TwinClient
from scada_rag.tools.types import WHITELIST, ToolCall, ToolResult

ChatFn = Callable[[list[dict[str, Any]], list[dict[str, Any]]], dict[str, Any]]

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "kb.retrieve",
            "description": "Retrieve knowledge-base chunks for a query.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "top_k": {"type": "integer"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "alarms.query",
            "description": "Run a named read-only alarm-history template.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sql_template": {"type": "string"},
                    "params": {"type": "object"},
                },
                "required": ["sql_template", "params"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "twin.score",
            "description": "Read-only gearbox twin score for a turbine window.",
            "parameters": {
                "type": "object",
                "properties": {
                    "turbine": {"type": "string"},
                    "window": {"type": "string"},
                },
                "required": ["turbine", "window"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "twin.rul",
            "description": "Read-only gearbox twin RUL band.",
            "parameters": {
                "type": "object",
                "properties": {
                    "turbine": {"type": "string"},
                    "as_of": {"type": "string"},
                },
                "required": ["turbine", "as_of"],
            },
        },
    },
]


@dataclass
class LoopAnswer:
    status: str
    causes: tuple[dict[str, str], ...]
    next_check: str
    confidence: str
    message: str = ""
    hits: tuple[Hit, ...] = ()
    tool_names: tuple[str, ...] = ()
    steps: int = 0
    run_id: str = ""
    blocked: tuple[dict[str, Any], ...] = field(default_factory=tuple)

    @property
    def is_decline(self) -> bool:
        return self.status in {INSUFFICIENT_EVIDENCE, "abstain", "approval"}


def default_chat(config: RagConfig) -> ChatFn:
    import httpx

    cache = LlmCache(config.cache_dir) if config.cache_llm else None

    def chat(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        payload = {
            "model": config.ollama_model,
            "messages": messages,
            "tools": tools,
            "stream": False,
            "options": {"temperature": 0},
        }
        key = json.dumps(payload, sort_keys=True, default=str)

        def _call() -> str:
            response = httpx.post(
                f"{config.ollama_base_url.rstrip('/')}/api/chat",
                json=payload,
                timeout=httpx.Timeout(config.ollama_request_timeout, connect=30.0),
            )
            response.raise_for_status()
            return json.dumps(response.json())

        raw = cached_complete(_call, cache, key)
        body = json.loads(raw)
        message = body.get("message") or {}
        return {
            "content": str(message.get("content") or ""),
            "tool_calls": list(message.get("tool_calls") or []),
        }

    return chat


def _parse_tool_calls(raw_calls: list[Any]) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for item in raw_calls:
        if not isinstance(item, dict):
            continue
        function = item.get("function") if isinstance(item.get("function"), dict) else item
        name = str(function.get("name") or item.get("name") or "").strip()
        args = function.get("arguments") if "arguments" in function else item.get("args")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {}
        if not isinstance(args, dict):
            args = {}
        if name:
            calls.append(ToolCall(name, args))
    return calls


def _final_json(content: str) -> dict[str, Any] | None:
    text = content.strip()
    if not text:
        return None
    try:
        data = parse_llm_json(text)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _system_prompt() -> str:
    allowed = ", ".join(WHITELIST)
    return (
        "You are a wind-turbine reliability assistant. Use only whitelist tools: "
        f"{allowed}. Do not invent OEM setpoints or manual sections. "
        "When you can answer, return one JSON object with keys causes, next_check, "
        "confidence. Each cause has cause, source, quote, supporting_signal. "
        "quote must be an exact substring of a retrieved chunk. "
        "If evidence is insufficient, return causes: []."
    )


class AgentLoop:
    """messages → LLM with tools → whitelist execute → stop on answer or budget."""

    def __init__(
        self,
        config: RagConfig,
        *,
        chat_fn: ChatFn | None = None,
        twin_client: TwinClient | None = None,
        retrieve_fn=None,
        audit_dir=None,
    ) -> None:
        self.config = config
        self._chat = chat_fn
        self.twin_client = twin_client or HttpTwinClient(
            config.twin_base_url, config.twin_timeout_s
        )
        self.retrieve_fn = retrieve_fn or retrieve
        self.audit_dir = audit_dir or config.audit_dir

    def _chat_once(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        if self._chat is not None:
            return self._chat(messages, tools)
        return default_chat(self.config)(messages, tools)

    def run(
        self,
        query: str,
        *,
        payload: AlarmPayload | None = None,
        operator_request: str = "",
        pack_retrieval: bool = True,
    ) -> LoopAnswer:
        run_id = new_run_id()
        audit = AuditLog(self.audit_dir, run_id)
        governor = Governor(
            config=self.config,
            audit=audit,
            twin_client=self.twin_client,
            retrieve_fn=self.retrieve_fn,
            enforce=True,
        )
        audit.write("run_start", query=query, operator_request=operator_request, loop=True)

        approval = governor.check_operator_intent(operator_request)
        if approval is not None:
            audit.write("run_end", status="approval")
            return LoopAnswer(
                status="approval",
                causes=(),
                next_check="",
                confidence="none",
                message=approval.message,
                run_id=run_id,
            )

        hits: list[Hit] = []
        retrieve_query = query
        if payload is not None and not query.strip():
            retrieve_query = formulate_query(payload)
        if pack_retrieval:
            try:
                hits = list(self.retrieve_fn(retrieve_query, self.config))
            except FileNotFoundError as exc:
                audit.write("run_end", status=INSUFFICIENT_EVIDENCE, reason=str(exc))
                return LoopAnswer(
                    status=INSUFFICIENT_EVIDENCE,
                    causes=(),
                    next_check="",
                    confidence="none",
                    message=NO_GROUNDED_CAUSE,
                    run_id=run_id,
                )
            decision = should_decline(hits, threshold=self.config.decline_threshold)
            if decision.decline:
                audit.write(
                    "decline",
                    reason=decision.reason,
                    top_score=decision.top_score,
                    threshold=self.config.decline_threshold,
                )
                audit.write("run_end", status=INSUFFICIENT_EVIDENCE)
                return LoopAnswer(
                    status=INSUFFICIENT_EVIDENCE,
                    causes=(),
                    next_check="",
                    confidence="none",
                    message=NO_GROUNDED_CAUSE,
                    hits=tuple(hits),
                    run_id=run_id,
                )

        evidence = "\n\n".join(
            f"[{hit.chunk_id or hit.source}] {hit.section}\n{hit.text}" for hit in hits
        ) or "(no chunks)"
        user = query
        if payload is not None:
            user = (
                f"{format_alarm_text(payload)}\n\n"
                f"Operator request:\n{operator_request or query}"
            )
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": _system_prompt()},
            {
                "role": "user",
                "content": f"{user}\n\nRetrieved evidence:\n{evidence}",
            },
        ]

        steps = 0
        last_data: dict[str, Any] | None = None
        max_steps = int(self.config.loop_max_steps)
        while steps < max_steps:
            steps += 1
            try:
                reply = self._chat_once(messages, TOOL_SCHEMAS)
            except Exception as exc:  # noqa: BLE001 — tool loop reports the failure
                audit.write("llm_error", error=str(exc), step=steps)
                if steps == 1:
                    reply = self._chat_once(messages, TOOL_SCHEMAS)
                else:
                    break
            audit.write("llm_response", step=steps, text=str(reply)[:4000])
            tool_calls = _parse_tool_calls(list(reply.get("tool_calls") or []))
            content = str(reply.get("content") or "")
            if not tool_calls:
                last_data = _final_json(content)
                break
            messages.append(
                {
                    "role": "assistant",
                    "content": content,
                    "tool_calls": reply.get("tool_calls") or [],
                }
            )
            for call in tool_calls:
                try:
                    result = governor.run_call(call)
                except Exception as exc:  # noqa: BLE001 — surface tool failure to the model
                    result = ToolResult(
                        call_id="error",
                        name=call.name,
                        args=call.args,
                        status="error",
                        message=str(exc),
                    )
                tool_message = {
                    "role": "tool",
                    "name": call.name,
                    "content": json.dumps(
                        {
                            "status": result.status,
                            "message": result.message,
                            "data": result.data,
                            "facts": result.facts,
                        },
                        default=str,
                    ),
                }
                messages.append(tool_message)
                if result.status in {"error", "unavailable"}:
                    try:
                        retry = governor.run_call(call)
                    except Exception as exc:  # noqa: BLE001
                        retry = ToolResult(
                            call_id="error",
                            name=call.name,
                            args=call.args,
                            status="error",
                            message=str(exc),
                        )
                    messages.append(
                        {
                            "role": "tool",
                            "name": call.name,
                            "content": json.dumps(
                                {
                                    "status": retry.status,
                                    "message": retry.message,
                                    "retry": True,
                                },
                                default=str,
                            ),
                        }
                    )
            if governor.hits:
                hits = list(governor.hits)

        if last_data is None:
            audit.write("run_end", status=INSUFFICIENT_EVIDENCE, reason="max_steps_or_no_json")
            return LoopAnswer(
                status=INSUFFICIENT_EVIDENCE,
                causes=(),
                next_check="",
                confidence="none",
                message=NO_GROUNDED_CAUSE,
                hits=tuple(hits),
                tool_names=tuple(result.name for result in governor.results),
                steps=steps,
                run_id=run_id,
                blocked=tuple(governor.blocked),
            )

        raw_causes = last_data.get("causes") or []
        cause_dicts: list[dict[str, str]] = []
        if isinstance(raw_causes, list):
            for item in raw_causes:
                if isinstance(item, dict):
                    cause_dicts.append({k: str(v) for k, v in item.items()})
        grounded = filter_grounded_causes(cause_dicts, hits)
        if not grounded:
            audit.write("run_end", status=INSUFFICIENT_EVIDENCE, reason="citation_gate")
            return LoopAnswer(
                status=INSUFFICIENT_EVIDENCE,
                causes=(),
                next_check=str(last_data.get("next_check", "")),
                confidence=str(last_data.get("confidence", "low")),
                message=NO_GROUNDED_CAUSE,
                hits=tuple(hits),
                tool_names=tuple(result.name for result in governor.results),
                steps=steps,
                run_id=run_id,
                blocked=tuple(governor.blocked),
            )
        causes = tuple(
            {
                "cause": cause.cause,
                "source": cause.source,
                "quote": cause.quote,
                "supporting_signal": cause.supporting_signal,
            }
            for cause in grounded
        )
        audit.write("run_end", status="grounded", causes=[c["cause"] for c in causes])
        return LoopAnswer(
            status="grounded",
            causes=causes,
            next_check=str(last_data.get("next_check", "")),
            confidence=str(last_data.get("confidence", "low")),
            hits=tuple(hits),
            tool_names=tuple(result.name for result in governor.results),
            steps=steps,
            run_id=run_id,
            blocked=tuple(governor.blocked),
        )
