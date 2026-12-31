"""Retrieval hit record shared by dense, hybrid, and grounding code."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Hit:
    score: float
    doc_title: str
    section: str
    source: str
    text: str
    component: str
    doc_type: str
    chunk_id: str = ""
