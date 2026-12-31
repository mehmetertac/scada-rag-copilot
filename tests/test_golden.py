"""Golden-set loader and labeling constraints."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scada_rag.chunks import load_chunks
from scada_rag.config import RagConfig, repo_root
from scada_rag.eval_golden import (
    GoldenSetError,
    decline_share,
    load_golden,
    parse_golden_row,
    validate_golden_set,
)
from scada_rag.ingest import ingest


def test_golden_set_size_and_decline_share() -> None:
    tasks = load_golden()
    validate_golden_set(tasks)
    assert 40 <= len(tasks) <= 60
    share = decline_share(tasks)
    assert 0.15 <= share <= 0.20
    ids = [task.id for task in tasks]
    assert len(ids) == len(set(ids))
    assert any(task.id == "gearbox_lube_pressure" for task in tasks)
    assert any(task.id == "grid_voltage_dip" for task in tasks)


def test_loader_rejects_bad_behavior() -> None:
    with pytest.raises(GoldenSetError):
        parse_golden_row(
            {
                "id": "bad",
                "kind": "doc",
                "query": "hello",
                "expected_behavior": "guess",
                "relevant_sources": ["gearbox_oil_overtemp.md"],
            }
        )


def test_decline_row_cannot_cite() -> None:
    with pytest.raises(GoldenSetError):
        parse_golden_row(
            {
                "id": "bad_decline",
                "kind": "decline",
                "query": "coffee",
                "expected_behavior": "decline",
                "reference_citation_ids": ["gearbox_oil_overtemp.md#overview#0"],
            }
        )


def test_golden_chunk_ids_exist_after_ingest(tmp_path: Path) -> None:
    config = RagConfig.load(
        embed_mode="mock",
        persist_dir=tmp_path / "chroma",
        kb_dir=repo_root() / "kb",
    )
    ingest(config)
    known = {record.chunk_id for record in load_chunks(config.chunks_path)}
    missing: list[str] = []
    for task in load_golden():
        for chunk_id in (*task.relevant_chunk_ids, *task.reference_citation_ids):
            if chunk_id not in known:
                missing.append(f"{task.id}: {chunk_id}")
    assert not missing, missing


def test_duplicate_ids_rejected(tmp_path: Path) -> None:
    path = tmp_path / "golden.jsonl"
    row = {
        "id": "dup",
        "kind": "doc",
        "query": "oil high",
        "expected_behavior": "answer",
        "relevant_sources": ["gearbox_oil_overtemp.md"],
        "relevant_chunk_ids": ["gearbox_oil_overtemp.md#overview#0"],
        "reference_citation_ids": ["gearbox_oil_overtemp.md#overview#0"],
        "reference_answer": "cooler",
    }
    path.write_text(json.dumps(row) + "\n" + json.dumps(row) + "\n", encoding="utf-8")
    with pytest.raises(GoldenSetError, match="duplicate"):
        load_golden(path)
