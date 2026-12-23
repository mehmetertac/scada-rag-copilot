"""History database build and read-only queries."""

from __future__ import annotations

from pathlib import Path

from scada_rag.history import build_history_db, open_history, scada_window


def test_build_and_read_window(tmp_path: Path) -> None:
    csv_path = tmp_path / "scada.csv"
    csv_path.write_text(
        "Timestamp,Turbine_ID,Gear_Oil_Temp_Avg,Gear_Bear_Temp_Avg,"
        "Grd_Prod_Pwr_Avg,Rtr_RPM_Avg,Nac_Temp_Avg,Amb_WindSpeed_Avg,"
        "Amb_WindDir_Relative_Avg\n"
        "2017-10-15T03:00:00Z,T06,50,70,400,11,18,8,0\n"
        "2017-10-15T03:10:00Z,T06,51,71,410,11,18,8,0\n",
        encoding="utf-8",
    )
    db = build_history_db(scada_csv=csv_path, db_path=tmp_path / "history.sqlite")
    conn = open_history(db)
    try:
        rows = scada_window(conn, turbine_id="T06", end_timestamp="2017-10-15T03:10:00Z", limit=10)
    finally:
        conn.close()
    assert len(rows) == 2
    assert rows[0]["timestamp"] == "2017-10-15T03:00:00Z"
