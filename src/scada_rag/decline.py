"""Structured decline when retrieval cannot support an answer."""

from __future__ import annotations

from dataclasses import dataclass

from scada_rag.grounding import NO_GROUNDED_CAUSE
from scada_rag.hits import Hit

INSUFFICIENT_EVIDENCE = "insufficient_evidence"


@dataclass(frozen=True)
class DeclineDecision:
    decline: bool
    status: str
    message: str
    reason: str
    top_score: float | None


def top_rerank_score(hits: list[Hit]) -> float | None:
    if not hits:
        return None
    return max(hit.score for hit in hits)


def should_decline(
    hits: list[Hit],
    *,
    threshold: float,
    require_chunk_id: bool = True,
) -> DeclineDecision:
    """Decline when there is no hit, no grounded chunk id, or the top score is below tau."""
    if not hits:
        return DeclineDecision(
            decline=True,
            status=INSUFFICIENT_EVIDENCE,
            message=NO_GROUNDED_CAUSE,
            reason="no_hits",
            top_score=None,
        )
    if require_chunk_id and not any(hit.chunk_id for hit in hits):
        return DeclineDecision(
            decline=True,
            status=INSUFFICIENT_EVIDENCE,
            message=NO_GROUNDED_CAUSE,
            reason="no_chunk_id",
            top_score=top_rerank_score(hits),
        )
    score = top_rerank_score(hits)
    if score is None or score < threshold:
        return DeclineDecision(
            decline=True,
            status=INSUFFICIENT_EVIDENCE,
            message=NO_GROUNDED_CAUSE,
            reason="below_threshold",
            top_score=score,
        )
    return DeclineDecision(
        decline=False,
        status="ok",
        message="",
        reason="",
        top_score=score,
    )
