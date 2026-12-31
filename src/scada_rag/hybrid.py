"""BM25, reciprocal rank fusion, and cross-encoder rerank."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence

from scada_rag.chunks import ChunkRecord
from scada_rag.hits import Hit

_TOKEN = re.compile(r"[a-z0-9_]+")
RerankFn = Callable[[str, list[Hit]], list[Hit]]

_RERANK_CACHE: dict[str, object] = {}


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def hit_from_chunk(record: ChunkRecord, score: float) -> Hit:
    return Hit(
        score=score,
        doc_title=record.doc_title,
        section=record.section,
        source=record.source,
        text=record.text,
        component=record.component,
        doc_type=record.doc_type,
        chunk_id=record.chunk_id,
    )


def bm25_rank(query: str, corpus: Sequence[ChunkRecord], *, top_k: int) -> list[Hit]:
    if top_k < 1 or not corpus:
        return []
    from rank_bm25 import BM25Okapi

    tokenized = [tokenize(record.text) or ["_"] for record in corpus]
    model = BM25Okapi(tokenized)
    scores = model.get_scores(tokenize(query) or ["_"])
    ranked = sorted(
        zip(corpus, scores, strict=True),
        key=lambda item: float(item[1]),
        reverse=True,
    )
    hits: list[Hit] = []
    for record, score in ranked[:top_k]:
        hits.append(hit_from_chunk(record, float(score)))
    return hits


def reciprocal_rank_fusion(
    ranked_lists: Sequence[Sequence[Hit]],
    *,
    k: int = 60,
    top_k: int = 20,
) -> list[Hit]:
    """Fuse ranked lists. Ties keep the first-seen hit payload."""
    scores: dict[str, float] = {}
    payload: dict[str, Hit] = {}
    for hits in ranked_lists:
        for rank, hit in enumerate(hits, start=1):
            key = hit.chunk_id or f"{hit.source}#{hit.section}#{hit.text[:40]}"
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
            payload.setdefault(key, hit)
    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    fused: list[Hit] = []
    for key, score in ordered[:top_k]:
        base = payload[key]
        fused.append(
            Hit(
                score=score,
                doc_title=base.doc_title,
                section=base.section,
                source=base.source,
                text=base.text,
                component=base.component,
                doc_type=base.doc_type,
                chunk_id=base.chunk_id,
            )
        )
    return fused


def mock_rerank(query: str, hits: list[Hit]) -> list[Hit]:
    """Token-overlap scorer for tests. Does not download a model."""
    query_tokens = set(tokenize(query))
    scored: list[Hit] = []
    for hit in hits:
        text_tokens = set(tokenize(hit.text))
        overlap = len(query_tokens & text_tokens)
        denom = math.sqrt(len(query_tokens) * len(text_tokens)) or 1.0
        score = overlap / denom
        scored.append(
            Hit(
                score=score,
                doc_title=hit.doc_title,
                section=hit.section,
                source=hit.source,
                text=hit.text,
                component=hit.component,
                doc_type=hit.doc_type,
                chunk_id=hit.chunk_id,
            )
        )
    scored.sort(key=lambda item: item.score, reverse=True)
    return scored


def _cross_encoder(model_name: str):
    cached = _RERANK_CACHE.get(model_name)
    if cached is not None:
        return cached
    from sentence_transformers import CrossEncoder

    model = CrossEncoder(model_name, device="cpu")
    _RERANK_CACHE[model_name] = model
    return model


def cross_encoder_rerank(query: str, hits: list[Hit], *, model_name: str) -> list[Hit]:
    if not hits:
        return []
    model = _cross_encoder(model_name)
    pairs = [(query, hit.text) for hit in hits]
    scores = model.predict(pairs)
    ranked: list[Hit] = []
    for hit, score in zip(hits, scores, strict=True):
        ranked.append(
            Hit(
                score=float(score),
                doc_title=hit.doc_title,
                section=hit.section,
                source=hit.source,
                text=hit.text,
                component=hit.component,
                doc_type=hit.doc_type,
                chunk_id=hit.chunk_id,
            )
        )
    ranked.sort(key=lambda item: item.score, reverse=True)
    return ranked


def build_reranker(config, rerank_fn: RerankFn | None = None) -> RerankFn:
    if rerank_fn is not None:
        return rerank_fn
    if config.rerank_mode == "mock" or config.embed_mode == "mock":
        return mock_rerank
    model_name = config.rerank_model

    def _run(query: str, hits: list[Hit]) -> list[Hit]:
        return cross_encoder_rerank(query, hits, model_name=model_name)

    return _run
