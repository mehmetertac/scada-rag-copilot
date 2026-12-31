"""BM25, RRF, mock rerank, and hybrid retrieve on a fixture store."""

from __future__ import annotations

from scada_rag.chunks import ChunkRecord, load_chunks
from scada_rag.config import RagConfig
from scada_rag.hybrid import bm25_rank, mock_rerank, reciprocal_rank_fusion
from scada_rag.ingest import ingest
from scada_rag.retrieve import Hit, retrieve, retrieve_vector


def _chunk(chunk_id: str, text: str, source: str = "gearbox.md") -> ChunkRecord:
    return ChunkRecord(
        chunk_id=chunk_id,
        text=text,
        doc_title="Gearbox",
        section="Overview",
        source=source,
        component="gearbox",
        doc_type="fault",
    )


def _hit(chunk_id: str, score: float, text: str = "bearing") -> Hit:
    return Hit(
        score=score,
        doc_title="T",
        section="Overview",
        source="gearbox.md",
        text=text,
        component="gearbox",
        doc_type="fault",
        chunk_id=chunk_id,
    )


def test_bm25_ranks_matching_chunk_first() -> None:
    corpus = [
        _chunk("a", "pitch angle deviation blade 2"),
        _chunk("b", "gearbox HSS bearing temperature at partial load"),
        _chunk("c", "grid undervoltage trip"),
    ]
    hits = bm25_rank("HSS bearing temperature", corpus, top_k=2)
    assert hits[0].chunk_id == "b"


def test_rrf_promotes_chunk_seen_in_both_lists() -> None:
    vector = [_hit("only_vec", 0.9), _hit("both", 0.8), _hit("low", 0.1)]
    lexical = [_hit("both", 4.0), _hit("only_bm25", 3.0)]
    fused = reciprocal_rank_fusion([vector, lexical], k=60, top_k=3)
    assert fused[0].chunk_id == "both"


def test_mock_rerank_prefers_token_overlap() -> None:
    hits = [
        _hit("pitch", 0.1, "pitch angle deviation blade"),
        _hit("bear", 0.1, "HSS bearing temperature rising"),
    ]
    ranked = mock_rerank("bearing temperature", hits)
    assert ranked[0].chunk_id == "bear"


def test_hybrid_retrieve_returns_chunk_ids(tmp_path, fixture_kb) -> None:
    config = RagConfig.load(
        embed_mode="mock",
        persist_dir=tmp_path / "chroma",
        kb_dir=fixture_kb,
        retrieval_mode="hybrid",
    )
    ingest(config)
    assert load_chunks(config.chunks_path)
    hits = retrieve("HSS bearing temperature", config, top_k=2, mode="hybrid")
    assert hits
    assert all(hit.chunk_id for hit in hits)
    vector = retrieve_vector("HSS bearing temperature", config, top_k=2)
    assert vector
