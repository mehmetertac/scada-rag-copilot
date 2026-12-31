"""Stable chunk ids and the BM25 corpus written at ingest."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

_SLUG = re.compile(r"[^a-z0-9]+")


def slug_section(section: str) -> str:
    slug = _SLUG.sub("_", section.strip().lower()).strip("_")
    return slug or "section"


def make_chunk_id(source: str, section: str, index: int) -> str:
    return f"{source}#{slug_section(section)}#{index}"


@dataclass(frozen=True)
class ChunkRecord:
    chunk_id: str
    text: str
    doc_title: str
    section: str
    source: str
    component: str
    doc_type: str


def assign_chunk_ids(nodes: list) -> list:
    """Write ``chunk_id`` onto each node's metadata. Mutates and returns ``nodes``."""
    counters: dict[tuple[str, str], int] = {}
    for node in nodes:
        meta = dict(node.metadata or {})
        source = str(meta.get("source", ""))
        section = str(meta.get("section", ""))
        key = (source, slug_section(section))
        index = counters.get(key, 0)
        counters[key] = index + 1
        chunk_id = make_chunk_id(source, section, index)
        meta["chunk_id"] = chunk_id
        node.metadata = meta
        excluded = list(getattr(node, "excluded_embed_metadata_keys", None) or [])
        if "chunk_id" not in excluded:
            excluded.append("chunk_id")
        node.excluded_embed_metadata_keys = excluded
        llm_excluded = list(getattr(node, "excluded_llm_metadata_keys", None) or [])
        if "chunk_id" not in llm_excluded:
            llm_excluded.append("chunk_id")
        node.excluded_llm_metadata_keys = llm_excluded
    return nodes


def records_from_nodes(nodes: list) -> list[ChunkRecord]:
    records: list[ChunkRecord] = []
    for node in nodes:
        meta = node.metadata or {}
        records.append(
            ChunkRecord(
                chunk_id=str(meta.get("chunk_id", "")),
                text=node.get_content(),
                doc_title=str(meta.get("doc_title", "")),
                section=str(meta.get("section", "")),
                source=str(meta.get("source", "")),
                component=str(meta.get("component", "")),
                doc_type=str(meta.get("doc_type", "")),
            )
        )
    return records


def write_chunks(path: Path, records: list[ChunkRecord]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(asdict(record), ensure_ascii=False) for record in records]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def load_chunks(path: Path) -> list[ChunkRecord]:
    if not path.is_file():
        raise FileNotFoundError(f"No chunk corpus at {path}. Run ingest first.")
    records: list[ChunkRecord] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        raw = json.loads(line)
        records.append(
            ChunkRecord(
                chunk_id=str(raw.get("chunk_id", "")),
                text=str(raw.get("text", "")),
                doc_title=str(raw.get("doc_title", "")),
                section=str(raw.get("section", "")),
                source=str(raw.get("source", "")),
                component=str(raw.get("component", "")),
                doc_type=str(raw.get("doc_type", "")),
            )
        )
    if not records:
        raise FileNotFoundError(f"Chunk corpus at {path} is empty. Run ingest first.")
    return records
