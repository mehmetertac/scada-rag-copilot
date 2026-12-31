"""Decline when rerank evidence is missing or below threshold."""

from __future__ import annotations

from scada_rag.decline import INSUFFICIENT_EVIDENCE, should_decline
from scada_rag.grounding import NO_GROUNDED_CAUSE
from scada_rag.retrieve import Hit


def _hit(score: float, chunk_id: str = "gearbox.md#overview#0") -> Hit:
    return Hit(
        score=score,
        doc_title="T",
        section="Overview",
        source="gearbox.md",
        text="bearing",
        component="gearbox",
        doc_type="fault",
        chunk_id=chunk_id,
    )


def test_decline_on_empty_hits() -> None:
    decision = should_decline([], threshold=0.0)
    assert decision.decline
    assert decision.status == INSUFFICIENT_EVIDENCE
    assert decision.message == NO_GROUNDED_CAUSE
    assert decision.reason == "no_hits"


def test_decline_below_threshold() -> None:
    decision = should_decline([_hit(-1.5)], threshold=0.0)
    assert decision.decline
    assert decision.reason == "below_threshold"


def test_keep_hit_above_threshold() -> None:
    decision = should_decline([_hit(1.2)], threshold=0.0)
    assert not decision.decline
    assert decision.status == "ok"


def test_decline_without_chunk_id() -> None:
    decision = should_decline([_hit(2.0, chunk_id="")], threshold=0.0)
    assert decision.decline
    assert decision.reason == "no_chunk_id"
