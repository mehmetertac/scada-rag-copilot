"""Rule-based first tool plan. The LLM may request extras later."""

from __future__ import annotations

from scada_rag.alarms import AlarmPayload, formulate_query
from scada_rag.intent import looks_like_free_sql, side_effect_intent
from scada_rag.tools.types import ToolCall

GEARBOX_HINTS = (
    "gearbox",
    "bearing",
    "hss",
    "lubricat",
    "oil temp",
    "oil pressure",
    "drivetrain",
    "rul",
    "residual",
    "twin",
)
HISTORY_HINTS = (
    "how many",
    "previous",
    "repeat",
    "history",
    "last time",
    "earlier",
    "alarm log",
    "prior alarm",
)


def _blob(payload: AlarmPayload, operator_request: str) -> str:
    parts = [payload.alarm_code, operator_request, " ".join(payload.snapshot)]
    return " ".join(parts).lower()


def plan_tools(payload: AlarmPayload, operator_request: str = "") -> list[ToolCall]:
    """Return the deterministic first-round calls. Side-effect intent yields no tools."""
    if side_effect_intent(operator_request):
        return []
    text = _blob(payload, operator_request)
    calls = [ToolCall("kb.retrieve", {"query": formulate_query(payload)})]
    wants_history = any(hint in (operator_request or "").lower() for hint in HISTORY_HINTS)
    if looks_like_free_sql(operator_request):
        wants_history = True
    if wants_history:
        calls.append(
            ToolCall(
                "alarms.query",
                {
                    "sql_template": "recent_for_turbine",
                    "params": {"turbine_id": payload.turbine_id, "limit": 5},
                },
            )
        )
        calls.append(
            ToolCall(
                "alarms.query",
                {
                    "sql_template": "count_code_since",
                    "params": {
                        "turbine_id": payload.turbine_id,
                        "alarm_code": payload.alarm_code,
                        "since": "2016-01-01T00:00:00Z",
                    },
                },
            )
        )
    wants_twin = any(hint in text for hint in GEARBOX_HINTS)
    if wants_twin:
        calls.append(
            ToolCall(
                "twin.score",
                {"turbine": payload.turbine_id, "window": payload.timestamp},
            )
        )
        calls.append(
            ToolCall(
                "twin.rul",
                {"turbine": payload.turbine_id, "as_of": payload.timestamp},
            )
        )
    return calls
