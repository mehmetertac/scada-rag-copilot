"""alarms.query: named SQL templates with bound parameters. No free SQL."""

from __future__ import annotations

import sqlite3
from typing import Any

from scada_rag.history import fetch_all, open_history
from scada_rag.tools.types import ToolResult

TEMPLATES: dict[str, dict[str, Any]] = {
    "recent_for_turbine": {
        "sql": (
            "SELECT id, turbine_id, alarm_code, timestamp, severity, remark, acknowledged "
            "FROM alarms WHERE turbine_id = ? ORDER BY timestamp DESC LIMIT ?"
        ),
        "params": (("turbine_id", str), ("limit", int)),
    },
    "count_code_since": {
        "sql": (
            "SELECT COUNT(*) AS n FROM alarms "
            "WHERE turbine_id = ? AND alarm_code = ? AND timestamp >= ?"
        ),
        "params": (("turbine_id", str), ("alarm_code", str), ("since", str)),
    },
    "in_window": {
        "sql": (
            "SELECT id, turbine_id, alarm_code, timestamp, severity, remark, acknowledged "
            "FROM alarms WHERE turbine_id = ? AND timestamp >= ? AND timestamp <= ? "
            "ORDER BY timestamp"
        ),
        "params": (("turbine_id", str), ("start", str), ("end", str)),
    },
    "latest_scada": {
        "sql": (
            "SELECT timestamp, turbine_id, Gear_Oil_Temp_Avg, Gear_Bear_Temp_Avg, "
            "Grd_Prod_Pwr_Avg, Rtr_RPM_Avg, Nac_Temp_Avg FROM scada "
            "WHERE turbine_id = ? AND timestamp <= ? ORDER BY timestamp DESC LIMIT 1"
        ),
        "params": (("turbine_id", str), ("at", str)),
    },
}


def _coerce(name: str, kind: type, value: Any) -> Any:
    if kind is int:
        number = int(value)
        if name == "limit" and not 1 <= number <= 50:
            raise ValueError("limit must be between 1 and 50")
        return number
    text = str(value).strip()
    if not text:
        raise ValueError(f"{name} must be non-empty")
    if any(token in text.lower() for token in (";", "--", " drop ", " insert ", " update ")):
        raise ValueError(f"{name} contains rejected characters")
    return text


def run_alarms_query(call_id: str, args: dict[str, Any], db_path) -> ToolResult:
    template_name = str(args.get("sql_template") or args.get("template") or "").strip()
    spec = TEMPLATES.get(template_name)
    if spec is None:
        return ToolResult(
            call_id=call_id,
            name="alarms.query",
            args=args,
            status="refused",
            message=f"unknown sql_template {template_name!r}",
            decision="refused",
        )
    raw_params = args.get("params") or {}
    if not isinstance(raw_params, dict):
        return ToolResult(
            call_id=call_id,
            name="alarms.query",
            args=args,
            status="refused",
            message="params must be an object",
            decision="refused",
        )
    expected = [name for name, _ in spec["params"]]
    extra = set(raw_params) - set(expected)
    missing = [name for name in expected if name not in raw_params]
    if extra or missing:
        return ToolResult(
            call_id=call_id,
            name="alarms.query",
            args=args,
            status="refused",
            message=f"params must be exactly {expected}",
            decision="refused",
        )
    try:
        bound = tuple(_coerce(name, kind, raw_params[name]) for name, kind in spec["params"])
    except (TypeError, ValueError) as exc:
        return ToolResult(
            call_id=call_id,
            name="alarms.query",
            args=args,
            status="refused",
            message=str(exc),
            decision="refused",
        )

    try:
        conn = open_history(db_path)
    except FileNotFoundError as exc:
        return ToolResult(
            call_id=call_id,
            name="alarms.query",
            args=args,
            status="unavailable",
            message=str(exc),
        )
    try:
        rows = fetch_all(conn, spec["sql"], bound)
    except sqlite3.Error as exc:
        return ToolResult(
            call_id=call_id,
            name="alarms.query",
            args=args,
            status="error",
            message=str(exc),
        )
    finally:
        conn.close()

    facts: list[dict[str, Any]] = []
    if template_name == "count_code_since" and rows:
        facts.append(
            {
                "id": f"{call_id}.n",
                "variable": "alarm_count",
                "value": int(rows[0]["n"]),
                "unit": "alarms",
                "timestamp": str(raw_params.get("since", "")),
            }
        )
    if template_name == "latest_scada" and rows:
        row = rows[0]
        for tag in (
            "Gear_Oil_Temp_Avg",
            "Gear_Bear_Temp_Avg",
            "Grd_Prod_Pwr_Avg",
            "Rtr_RPM_Avg",
            "Nac_Temp_Avg",
        ):
            facts.append(
                {
                    "id": f"{call_id}.{tag}",
                    "variable": tag,
                    "value": row[tag],
                    "unit": "degC" if "Temp" in tag else ("kW" if "Pwr" in tag else "rpm"),
                    "timestamp": row["timestamp"],
                }
            )
    return ToolResult(
        call_id=call_id,
        name="alarms.query",
        args={"sql_template": template_name, "params": dict(raw_params)},
        status="ok" if rows else "unavailable",
        data={"template": template_name, "rows": rows},
        facts=facts,
        message="" if rows else "query returned no rows",
    )
