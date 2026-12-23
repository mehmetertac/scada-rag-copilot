"""Optional live check against the sibling twin service."""

from __future__ import annotations

import pytest

from scada_rag.config import RagConfig
from scada_rag.tools.twin import HttpTwinClient, run_twin_rul, run_twin_score


def _live_client() -> HttpTwinClient:
    config = RagConfig.load()
    client = HttpTwinClient(config.twin_base_url, timeout_s=5.0)
    try:
        health = client.health()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"twin service not running: {exc}")
    if health.get("status") != "ok":
        pytest.skip("twin service unhealthy")
    return client


@pytest.mark.integration
def test_live_twin_score_and_rul() -> None:
    config = RagConfig.load()
    if not config.history_db.exists():
        pytest.skip("history db missing")
    client = _live_client()
    score = run_twin_score(
        "live_score",
        {"turbine": "T06", "window": "2017-08-15T12:00:00Z"},
        config,
        client,
    )
    assert score.status == "ok"
    rul = run_twin_rul(
        "live_rul",
        {"turbine": "T06", "as_of": "2017-08-15T12:00:00Z"},
        config,
        client,
    )
    assert rul.status == "ok"
