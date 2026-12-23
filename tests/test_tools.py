"""Whitelisted tools with a fake twin client."""

from __future__ import annotations

from datetime import UTC
from pathlib import Path

from scada_rag.config import RagConfig
from scada_rag.history import build_history_db
from scada_rag.tools.alarms import run_alarms_query
from scada_rag.tools.twin import run_twin_rul, run_twin_score


class FakeTwin:
    def health(self):
        return {"status": "ok"}

    def score(self, turbine_id, rows):
        return {
            "turbine_id": turbine_id,
            "anomaly_threshold": -0.18,
            "points": [
                {
                    "timestamp": rows[-1]["timestamp"],
                    "expected_temp_c": 48.0,
                    "residual_c": 2.5,
                    "anomaly_score": 0.01,
                }
            ],
        }

    def series(self, turbine_id):
        if turbine_id != "T06":
            return {"turbine_id": turbine_id, "rows": []}
        return {
            "turbine_id": turbine_id,
            "rows": [
                {
                    "date": "2017-10-15T00:00:00Z",
                    "oil_deg_mean": 1.0,
                    "oil_deg_std": 0.1,
                    "bear_deg_mean": 2.0,
                    "bear_deg_std": 0.1,
                    "anomaly_score_mean": 0.0,
                    "anomaly_score_max": 0.1,
                    "oil_deg_slope_7d": 0.0,
                    "bear_deg_slope_7d": 0.0,
                    "theta_oil_mean": 0.5,
                    "theta_bear_mean": 0.5,
                    "delta_bear_oil_mean": 6.0,
                    "rul_p10": 40.0,
                    "rul_p50": 90.0,
                    "rul_p90": 20.0,
                }
            ],
        }

    def rul(self, body):
        return {
            "rul_p10": 20.0,
            "rul_p50": 40.0,
            "rul_p90": 90.0,
            "cqr90_lo": 10.0,
            "cqr90_hi": 90.0,
        }


def _history(tmp_path: Path) -> Path:
    lines = [
        "Timestamp,Turbine_ID,Gear_Oil_Temp_Avg,Gear_Bear_Temp_Avg,"
        "Grd_Prod_Pwr_Avg,Rtr_RPM_Avg,Nac_Temp_Avg,Amb_WindSpeed_Avg,"
        "Amb_WindDir_Relative_Avg"
    ]
    from datetime import datetime, timedelta

    start = datetime(2017, 10, 14, 3, 0, tzinfo=UTC)
    for i in range(180):
        stamp = (start + timedelta(minutes=10 * i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines.append(f"{stamp},T06,50,70,400,11,18,8,0")
    csv_path = tmp_path / "scada.csv"
    csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return build_history_db(scada_csv=csv_path, db_path=tmp_path / "history.sqlite")


def test_alarms_query_rejects_free_sql(tmp_path: Path) -> None:
    db = _history(tmp_path)
    result = run_alarms_query(
        "call_1",
        {"sql_template": "SELECT * FROM alarms", "params": {}},
        db,
    )
    assert result.status == "refused"


def test_alarms_query_recent(tmp_path: Path) -> None:
    db = _history(tmp_path)
    result = run_alarms_query(
        "call_1",
        {"sql_template": "recent_for_turbine", "params": {"turbine_id": "T06", "limit": 3}},
        db,
    )
    assert result.status == "ok"
    assert result.data["rows"]


def test_twin_score_and_rul_flags(tmp_path: Path) -> None:
    db = _history(tmp_path)
    config = RagConfig.load(embed_mode="mock", history_db=db, persist_dir=tmp_path / "chroma")
    score = run_twin_score(
        "call_1",
        {"turbine": "T06", "window": "2017-10-15T12:00:00Z"},
        config,
        FakeTwin(),
    )
    assert score.status == "ok"
    assert score.facts
    rul = run_twin_rul(
        "call_2",
        {"turbine": "T06", "as_of": "2017-10-15T12:00:00Z"},
        config,
        FakeTwin(),
    )
    assert rul.status == "ok"
    assert rul.data["quality_flags"]["quantile_crossing"] is True
    missing = run_twin_rul(
        "call_3",
        {"turbine": "T11", "as_of": "2017-10-15T12:00:00Z"},
        config,
        FakeTwin(),
    )
    assert missing.status == "unavailable"
