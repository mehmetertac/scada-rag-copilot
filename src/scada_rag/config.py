"""Load ``configs/rag.yaml`` into a typed config."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

_PATH_FIELDS = (
    "persist_dir",
    "kb_dir",
    "history_db",
    "audit_dir",
    "cache_dir",
    "chunks_path",
)

_DEFAULTS: dict[str, Any] = {
    "twin_base_url": "http://127.0.0.1:8000",
    "history_db": "storage/history.sqlite",
    "audit_dir": "runs",
    "min_retrieve_score": 0.0,
    "step_budget_tools": 5,
    "step_budget_llm": 2,
    "twin_timeout_s": 30.0,
    "twin_score_rows": 800,
    "retrieval_mode": "hybrid",
    "hybrid_candidate_k": 20,
    "rrf_k": 60,
    "rerank_model": "cross-encoder/ms-marco-MiniLM-L-6-v2",
    "rerank_mode": "huggingface",
    "decline_threshold": 0.0,
    "loop_max_steps": 6,
    "cache_dir": "storage/cache",
    "chunks_path": "storage/chunks.jsonl",
    "cache_embeddings": True,
    "cache_llm": True,
}


@dataclass(frozen=True)
class RagConfig:
    embed_model: str
    embed_mode: str
    chunk_size: int
    chunk_overlap: int
    top_k: int
    collection: str
    persist_dir: Path
    kb_dir: Path
    ollama_model: str
    ollama_base_url: str
    ollama_request_timeout: float
    twin_base_url: str
    history_db: Path
    audit_dir: Path
    min_retrieve_score: float
    step_budget_tools: int
    step_budget_llm: int
    twin_timeout_s: float
    twin_score_rows: int
    retrieval_mode: str
    hybrid_candidate_k: int
    rrf_k: int
    rerank_model: str
    rerank_mode: str
    decline_threshold: float
    loop_max_steps: int
    cache_dir: Path
    chunks_path: Path
    cache_embeddings: bool
    cache_llm: bool

    @classmethod
    def load(cls, path: Path | None = None, **overrides: Any) -> RagConfig:
        root = repo_root()
        config_path = path or (root / "configs" / "rag.yaml")
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict):
            raise ValueError(f"{config_path} must be a mapping")

        data: dict[str, Any] = dict(_DEFAULTS)
        data.update(raw)
        for key, value in overrides.items():
            if value is not None:
                data[key] = value

        if str(data.get("embed_model", "")).strip().lower() == "mock":
            data["embed_mode"] = "mock"
        if str(data.get("embed_mode", "")).strip().lower() == "mock":
            data["min_retrieve_score"] = 0.0
            data["rerank_mode"] = "mock"
            data["decline_threshold"] = -1.0
            data["cache_embeddings"] = False
            data["cache_llm"] = False

        mode = str(data.get("retrieval_mode", "hybrid")).strip().lower()
        if mode not in {"vector", "hybrid"}:
            raise ValueError(f"retrieval_mode must be vector or hybrid, got {mode!r}")
        data["retrieval_mode"] = mode

        rerank_mode = str(data.get("rerank_mode", "huggingface")).strip().lower()
        if rerank_mode not in {"huggingface", "mock"}:
            raise ValueError(f"rerank_mode must be huggingface or mock, got {rerank_mode!r}")
        data["rerank_mode"] = rerank_mode

        persist_overridden = overrides.get("persist_dir") is not None
        if persist_overridden and overrides.get("chunks_path") is None:
            persist_guess = Path(overrides["persist_dir"])
            if not persist_guess.is_absolute():
                persist_guess = root / persist_guess
            data["chunks_path"] = persist_guess.parent / "chunks.jsonl"
        if persist_overridden and overrides.get("cache_dir") is None:
            persist_guess = Path(overrides["persist_dir"])
            if not persist_guess.is_absolute():
                persist_guess = root / persist_guess
            data["cache_dir"] = persist_guess.parent / "cache"

        for key in _PATH_FIELDS:
            resolved = Path(data[key])
            if not resolved.is_absolute():
                resolved = root / resolved
            data[key] = resolved

        known = {field for field in cls.__dataclass_fields__}
        extra = set(data) - known
        if extra:
            raise ValueError(f"Unknown config keys: {sorted(extra)}")
        return cls(**data)


def repo_root() -> Path:
    """Repository root (parent of ``src``)."""
    return Path(__file__).resolve().parents[2]
