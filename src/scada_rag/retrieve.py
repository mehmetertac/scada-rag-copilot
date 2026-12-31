"""Top-k retrieval with document title and section metadata."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from llama_index.core import VectorStoreIndex

from scada_rag.chunks import load_chunks
from scada_rag.config import RagConfig
from scada_rag.embeddings import build_embed_model
from scada_rag.hits import Hit
from scada_rag.hybrid import bm25_rank, build_reranker, reciprocal_rank_fusion
from scada_rag.store import collection_count, open_vector_store

logger = logging.getLogger(__name__)


def _open_index(config: RagConfig):
    embed_model = build_embed_model(config)
    try:
        vector_store = open_vector_store(config.persist_dir, config.collection, reset=False)
    except Exception as exc:
        raise FileNotFoundError(
            f"No collection {config.collection!r} in {config.persist_dir}. Run ingest first."
        ) from exc
    if collection_count(vector_store) == 0:
        raise FileNotFoundError(
            f"Collection {config.collection!r} in {config.persist_dir} is empty. Run ingest first."
        )
    return VectorStoreIndex.from_vector_store(vector_store, embed_model=embed_model)


def _nodes_to_hits(nodes) -> list[Hit]:
    hits: list[Hit] = []
    for node in nodes:
        source_node = node.node
        meta = source_node.metadata or {}
        hits.append(
            Hit(
                score=float(node.score or 0.0),
                doc_title=str(meta.get("doc_title", "")),
                section=str(meta.get("section", "")),
                source=str(meta.get("source", "")),
                text=source_node.get_content(),
                component=str(meta.get("component", "")),
                doc_type=str(meta.get("doc_type", "")),
                chunk_id=str(meta.get("chunk_id", "")),
            )
        )
    return hits


def retrieve_vector(query: str, config: RagConfig, *, top_k: int) -> list[Hit]:
    """v0.2 dense retrieval. Scores are cosine similarities."""
    index = _open_index(config)
    nodes = index.as_retriever(similarity_top_k=top_k).retrieve(query)
    return _nodes_to_hits(nodes)


def retrieve_hybrid(
    query: str,
    config: RagConfig,
    *,
    top_k: int,
    rerank_fn=None,
) -> list[Hit]:
    """BM25 + dense ranks, RRF, then rerank fused candidates down to ``top_k``."""
    candidate_k = max(int(config.hybrid_candidate_k), top_k)
    vector_hits = retrieve_vector(query, config, top_k=candidate_k)
    corpus = load_chunks(config.chunks_path)
    lexical_hits = bm25_rank(query, corpus, top_k=candidate_k)
    fused = reciprocal_rank_fusion(
        [vector_hits, lexical_hits],
        k=int(config.rrf_k),
        top_k=candidate_k,
    )
    reranker = build_reranker(config, rerank_fn=rerank_fn)
    reranked = reranker(query, fused)
    return reranked[:top_k]


def retrieve(
    query: str,
    config: RagConfig,
    *,
    top_k: int | None = None,
    mode: str | None = None,
    rerank_fn=None,
) -> list[Hit]:
    """Return the top-k chunks for ``query``. Requires a prior :func:`ingest`."""
    k = top_k if top_k is not None else config.top_k
    if k < 1:
        raise ValueError("top_k must be >= 1")
    retrieval_mode = (mode or config.retrieval_mode).strip().lower()
    if retrieval_mode == "vector":
        hits = retrieve_vector(query, config, top_k=k)
    elif retrieval_mode == "hybrid":
        hits = retrieve_hybrid(query, config, top_k=k, rerank_fn=rerank_fn)
    else:
        raise ValueError(f"Unknown retrieval mode {retrieval_mode!r}")
    logger.info("Retrieved %s hits for query (%s)", len(hits), retrieval_mode)
    return hits


def format_hits(hits: list[Hit]) -> str:
    if not hits:
        return "No hits."
    blocks: list[str] = []
    for rank, hit in enumerate(hits, start=1):
        preview = " ".join(hit.text.split())
        if len(preview) > 280:
            preview = preview[:277] + "..."
        chunk = f"  {hit.chunk_id}" if hit.chunk_id else ""
        blocks.append(
            f"{rank}. score={hit.score:.3f}  {hit.doc_title} / {hit.section}  "
            f"[{hit.source}]{chunk}\n"
            f"   {preview}"
        )
    return "\n".join(blocks)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Retrieve knowledge-base chunks for an alarm query."
    )
    parser.add_argument("--query", required=True)
    parser.add_argument("--top-k", type=int, default=None)
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--embed-mode", choices=["huggingface", "mock"], default=None)
    parser.add_argument("--persist-dir", type=Path, default=None)
    parser.add_argument("--mode", choices=["vector", "hybrid"], default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = build_parser().parse_args(argv)
    config = RagConfig.load(
        path=args.config,
        embed_mode=args.embed_mode,
        persist_dir=args.persist_dir,
        retrieval_mode=args.mode,
    )
    try:
        hits = retrieve(args.query, config, top_k=args.top_k, mode=args.mode)
    except FileNotFoundError as exc:
        print(exc)
        return 2
    print(format_hits(hits))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
