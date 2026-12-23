"""twin.score and twin.rul adapters over the sibling FastAPI service."""

from __future__ import annotations

from typing import Any, Protocol

from scada_rag.config import RagConfig
from scada_rag.history import open_history, scada_window
from scada_rag.tools.types import ToolResult, unavailable

MIN_SCADA_ROWS = 160
RUL_FEATURES = (
    "oil_deg_mean",
    "oil_deg_std",
    "bear_deg_mean",
    "bear_deg_std",
    "anomaly_score_mean",
    "anomaly_score_max",
    "oil_deg_slope_7d",
    "bear_deg_slope_7d",
    "theta_oil_mean",
    "theta_bear_mean",
    "delta_bear_oil_mean",
)


class TwinClient(Protocol):
    def health(self) -> dict[str, Any]: ...
    def score(self, turbine_id: str, rows: list[dict[str, Any]]) -> dict[str, Any]: ...
    def series(self, turbine_id: str) -> dict[str, Any]: ...
    def rul(self, body: dict[str, Any]) -> dict[str, Any]: ...


class HttpTwinClient:
    def __init__(self, base_url: str, timeout_s: float) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s

    def _client(self):
        import httpx

        return httpx.Client(timeout=self.timeout_s)

    def health(self) -> dict[str, Any]:
        with self._client() as client:
            response = client.get(f"{self.base_url}/health")
            response.raise_for_status()
            return response.json()

    def score(self, turbine_id: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
        with self._client() as client:
            response = client.post(
                f"{self.base_url}/twin/score",
                json={"turbine_id": turbine_id, "rows": rows},
            )
            response.raise_for_status()
            return response.json()

    def series(self, turbine_id: str) -> dict[str, Any]:
        with self._client() as client:
            response = client.get(f"{self.base_url}/twin/series", params={"turbine": turbine_id})
            if response.status_code == 404:
                return {"turbine_id": turbine_id, "rows": []}
            response.raise_for_status()
            return response.json()

    def rul(self, body: dict[str, Any]) -> dict[str, Any]:
        with self._client() as client:
            response = client.post(f"{self.base_url}/twin/rul", json=body)
            response.raise_for_status()
            return response.json()


def _offline(call_id: str, name: str, args: dict[str, Any], exc: Exception) -> ToolResult:
    return unavailable(call_id, name, args, f"twin service unavailable: {exc}")


def run_twin_score(
    call_id: str,
    args: dict[str, Any],
    config: RagConfig,
    client: TwinClient,
) -> ToolResult:
    turbine = str(args.get("turbine") or args.get("turbine_id") or "").strip()
    window_end = str(args.get("window") or args.get("window_end") or "").strip()
    if not turbine or not window_end:
        return ToolResult(
            call_id=call_id,
            name="twin.score",
            args=args,
            status="refused",
            message="twin.score needs turbine and window (alarm timestamp)",
            decision="refused",
        )
    try:
        conn = open_history(config.history_db)
    except FileNotFoundError as exc:
        return unavailable(call_id, "twin.score", args, str(exc))
    try:
        rows = scada_window(
            conn,
            turbine_id=turbine,
            end_timestamp=window_end,
            limit=int(config.twin_score_rows),
        )
    finally:
        conn.close()
    if len(rows) < MIN_SCADA_ROWS:
        return unavailable(
            call_id,
            "twin.score",
            args,
            (
                f"need {MIN_SCADA_ROWS} SCADA rows for {turbine} "
                f"at or before {window_end}; got {len(rows)}"
            ),
        )
    last_ts = str(rows[-1]["timestamp"])
    if last_ts[:10] != window_end[:10]:
        return unavailable(
            call_id,
            "twin.score",
            args,
            f"latest SCADA for {turbine} is {last_ts}, not the alarm day {window_end[:10]}",
        )
    try:
        payload = client.score(turbine, rows)
    except Exception as exc:  # noqa: BLE001 — typed unavailable for any transport failure
        return _offline(call_id, "twin.score", args, exc)

    points = payload.get("points") or []
    if not points:
        return unavailable(call_id, "twin.score", args, "twin.score returned no points")
    last = points[-1]
    if str(last["timestamp"])[:10] != window_end[:10]:
        return unavailable(
            call_id,
            "twin.score",
            args,
            (
                f"twin scored {turbine} only through {last['timestamp']}, "
                f"not the alarm day {window_end[:10]}"
            ),
        )
    threshold = float(payload.get("anomaly_threshold"))
    score = float(last["anomaly_score"])
    above = score > threshold
    facts = [
        {
            "id": f"{call_id}.residual_c",
            "variable": "oil_residual",
            "value": round(float(last["residual_c"]), 3),
            "unit": "degC",
            "timestamp": last["timestamp"],
        },
        {
            "id": f"{call_id}.expected_temp_c",
            "variable": "expected_oil_temp",
            "value": round(float(last["expected_temp_c"]), 3),
            "unit": "degC",
            "timestamp": last["timestamp"],
        },
        {
            "id": f"{call_id}.anomaly_score",
            "variable": "anomaly_score",
            "value": round(score, 4),
            "unit": "score",
            "timestamp": last["timestamp"],
        },
        {
            "id": f"{call_id}.anomaly_threshold",
            "variable": "anomaly_threshold",
            "value": round(threshold, 4),
            "unit": "score",
            "timestamp": last["timestamp"],
        },
    ]
    return ToolResult(
        call_id=call_id,
        name="twin.score",
        args={"turbine": turbine, "window": window_end},
        status="ok",
        data={
            "turbine_id": turbine,
            "n_rows": len(rows),
            "n_points": len(points),
            "last": last,
            "anomaly_threshold": threshold,
            "quality_flags": {
                "anomaly_above_threshold": above,
                "threshold_rarely_quiet": True,
                "note": (
                    "On the demo timeline the anomaly score sits above threshold on most days. "
                    "Treat a single above-threshold score as weak evidence."
                ),
            },
        },
        facts=facts,
    )


def _pick_series_row(rows: list[dict[str, Any]], as_of: str) -> dict[str, Any] | None:
    chosen = None
    day = as_of[:10]
    for row in rows:
        stamp = str(row.get("date") or "")[:10]
        if stamp and stamp <= day:
            chosen = row
    return chosen


def run_twin_rul(
    call_id: str,
    args: dict[str, Any],
    config: RagConfig,
    client: TwinClient,
) -> ToolResult:
    turbine = str(args.get("turbine") or args.get("turbine_id") or "").strip()
    as_of = str(args.get("as_of") or args.get("window") or "").strip()
    if not turbine or not as_of:
        return ToolResult(
            call_id=call_id,
            name="twin.rul",
            args=args,
            status="refused",
            message="twin.rul needs turbine and as_of (alarm timestamp)",
            decision="refused",
        )
    try:
        series = client.series(turbine)
    except Exception as exc:  # noqa: BLE001
        return _offline(call_id, "twin.rul", args, exc)
    rows = list(series.get("rows") or [])
    row = _pick_series_row(rows, as_of)
    if row is None:
        return unavailable(
            call_id,
            "twin.rul",
            args,
            f"no twin daily row for {turbine} on or before {as_of[:10]}",
        )
    series_day = str(row.get("date") or "")[:10]
    if series_day != as_of[:10]:
        return unavailable(
            call_id,
            "twin.rul",
            args,
            (
                f"latest twin daily row for {turbine} is {series_day}, "
                f"not the alarm day {as_of[:10]}"
            ),
        )
    raw_p10 = float(row["rul_p10"])
    raw_p50 = float(row["rul_p50"])
    raw_p90 = float(row["rul_p90"])
    crossing = not (raw_p10 <= raw_p50 <= raw_p90)
    body = {"turbine_id": turbine, "date": str(row.get("date"))}
    for key in RUL_FEATURES:
        body[key] = float(row[key])
    try:
        payload = client.rul(body)
    except Exception as exc:  # noqa: BLE001
        return _offline(call_id, "twin.rul", args, exc)

    stamp = str(row.get("date") or as_of)
    facts = [
        {
            "id": f"{call_id}.rul_p10",
            "variable": "rul_p10",
            "value": round(float(payload["rul_p10"]), 2),
            "unit": "days",
            "timestamp": stamp,
        },
        {
            "id": f"{call_id}.rul_p50",
            "variable": "rul_p50",
            "value": round(float(payload["rul_p50"]), 2),
            "unit": "days",
            "timestamp": stamp,
        },
        {
            "id": f"{call_id}.rul_p90",
            "variable": "rul_p90",
            "value": round(float(payload["rul_p90"]), 2),
            "unit": "days",
            "timestamp": stamp,
        },
        {
            "id": f"{call_id}.cqr90_lo",
            "variable": "cqr90_lo",
            "value": round(float(payload["cqr90_lo"]), 2),
            "unit": "days",
            "timestamp": stamp,
        },
        {
            "id": f"{call_id}.cqr90_hi",
            "variable": "cqr90_hi",
            "value": round(float(payload["cqr90_hi"]), 2),
            "unit": "days",
            "timestamp": stamp,
        },
    ]
    return ToolResult(
        call_id=call_id,
        name="twin.rul",
        args={"turbine": turbine, "as_of": as_of},
        status="ok",
        data={
            "response": payload,
            "series_date": stamp,
            "raw_quantiles": {"p10": raw_p10, "p50": raw_p50, "p90": raw_p90},
            "quality_flags": {
                "quantile_crossing": crossing,
                "api_sorts_quantiles": True,
                "note": (
                    "The serving timeline stores unordered P10/P50/P90 on some days. "
                    "The API sorts them. A crossing flag means the raw band was not ordered."
                ),
            },
        },
        facts=facts,
    )
