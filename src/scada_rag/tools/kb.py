"""kb.retrieve: existing retriever plus an optional score cutoff."""

from __future__ import annotations

from typing import Any

from scada_rag.config import RagConfig
from scada_rag.retrieve import Hit, retrieve
from scada_rag.tools.types import ToolResult, unavailable


def run_kb_retrieve(
    call_id: str,
    args: dict[str, Any],
    config: RagConfig,
    *,
    retrieve_fn=retrieve,
) -> tuple[ToolResult, list[Hit]]:
    query = str(args.get("query") or "").strip()
    if not query:
        return (
            ToolResult(
                call_id=call_id,
                name="kb.retrieve",
                args=args,
                status="refused",
                message="query must be a non-empty string",
                decision="refused",
            ),
            [],
        )
    top_k = args.get("top_k")
    try:
        hits = retrieve_fn(query, config, top_k=int(top_k) if top_k else None)
    except FileNotFoundError as exc:
        return unavailable(call_id, "kb.retrieve", args, str(exc)), []

    cutoff = float(config.min_retrieve_score)
    kept = [hit for hit in hits if hit.score >= cutoff] if cutoff > 0 else list(hits)
    facts = [
        {
            "id": f"{call_id}.hit{rank}",
            "variable": "retrieve_score",
            "value": round(hit.score, 3),
            "unit": "cosine",
            "timestamp": "",
            "source": hit.source,
        }
        for rank, hit in enumerate(kept, start=1)
    ]
    result = ToolResult(
        call_id=call_id,
        name="kb.retrieve",
        args={"query": query, "top_k": top_k or config.top_k},
        status="ok" if kept else "unavailable",
        data={
            "query": query,
            "hits": [
                {
                    "source": hit.source,
                    "section": hit.section,
                    "score": hit.score,
                    "text": hit.text,
                    "doc_title": hit.doc_title,
                }
                for hit in kept
            ],
            "dropped_below_cutoff": len(hits) - len(kept),
            "cutoff": cutoff,
        },
        facts=facts,
        message="" if kept else "no knowledge-base section passed the relevance cutoff",
    )
    return result, kept
