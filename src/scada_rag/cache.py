"""Disk caches for embeddings and eval LLM calls."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from llama_index.core.base.embeddings.base import BaseEmbedding


def _digest(*parts: str) -> str:
    hasher = hashlib.sha256()
    for part in parts:
        hasher.update(part.encode("utf-8"))
        hasher.update(b"\0")
    return hasher.hexdigest()


class EmbeddingCache:
    """JSON files under ``cache_dir / embeddings`` keyed by model and text."""

    def __init__(self, cache_dir: Path, model_name: str) -> None:
        self.root = Path(cache_dir) / "embeddings"
        self.model_name = model_name
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, kind: str, text: str) -> Path:
        return self.root / f"{_digest(self.model_name, kind, text)}.json"

    def get(self, kind: str, text: str) -> list[float] | None:
        path = self._path(kind, text)
        if not path.is_file():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        vector = payload.get("vector")
        if not isinstance(vector, list):
            return None
        return [float(value) for value in vector]

    def put(self, kind: str, text: str, vector: list[float]) -> None:
        path = self._path(kind, text)
        path.write_text(json.dumps({"vector": vector}), encoding="utf-8")


class CachedEmbedding(BaseEmbedding):
    """Wrap an embedder and persist vectors on disk."""

    def __init__(self, inner: BaseEmbedding, cache: EmbeddingCache, **kwargs: object) -> None:
        dim = int(getattr(inner, "embed_dim", 0) or 0)
        super().__init__(
            model_name=str(getattr(inner, "model_name", "cached")),
            embed_dim=dim or None,
            **kwargs,
        )
        self._inner = inner
        self._cache = cache

    def _lookup(self, kind: str, text: str, compute) -> list[float]:
        hit = self._cache.get(kind, text)
        if hit is not None:
            return hit
        vector = list(compute(text))
        self._cache.put(kind, text, vector)
        return vector

    def _get_text_embedding(self, text: str) -> list[float]:
        return self._lookup("text", text, self._inner.get_text_embedding)

    def _get_query_embedding(self, query: str) -> list[float]:
        return self._lookup("query", query, self._inner.get_query_embedding)

    async def _aget_text_embedding(self, text: str) -> list[float]:
        return self._get_text_embedding(text)

    async def _aget_query_embedding(self, query: str) -> list[float]:
        return self._get_query_embedding(query)


class LlmCache:
    """JSON files under ``cache_dir / llm`` keyed by a prompt hash."""

    def __init__(self, cache_dir: Path) -> None:
        self.root = Path(cache_dir) / "llm"
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        return self.root / f"{_digest(key)}.json"

    def get(self, key: str) -> str | None:
        path = self._path(key)
        if not path.is_file():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        text = payload.get("text")
        return str(text) if text is not None else None

    def put(self, key: str, text: str) -> None:
        self._path(key).write_text(json.dumps({"text": text}), encoding="utf-8")


def cached_complete(complete, cache: LlmCache | None, prompt: str) -> str:
    """Return a cached completion when ``cache`` is set."""
    if cache is None:
        return complete(prompt)
    hit = cache.get(prompt)
    if hit is not None:
        return hit
    text = complete(prompt)
    cache.put(prompt, text)
    return text


def cache_from_config(config: Any) -> LlmCache | None:
    if not getattr(config, "cache_llm", False):
        return None
    return LlmCache(config.cache_dir)
