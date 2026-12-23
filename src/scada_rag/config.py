"""Load ``configs/rag.yaml`` into a typed config."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

_PATH_FIELDS = ("persist_dir", "kb_dir", "history_db", "audit_dir")

_DEFAULTS: dict[str, Any] = {
    "twin_base_url": "http://127.0.0.1:8000",
    "history_db": "storage/history.sqlite",
    "audit_dir": "runs",
    "min_retrieve_score": 0.0,
    "step_budget_tools": 5,
    "step_budget_llm": 2,
    "twin_timeout_s": 30.0,
    "twin_score_rows": 800,
}


def repo_root() -> Path:
    """Repository root (parent of ``src``)."""
    return Path(__file__).resolve().parents[2]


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
