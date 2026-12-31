"""Disk cache for embeddings and LLM completions."""

from __future__ import annotations

from scada_rag.cache import EmbeddingCache, LlmCache, cached_complete
from scada_rag.embeddings import HashEmbedding


def test_embedding_cache_roundtrip(tmp_path) -> None:
    cache = EmbeddingCache(tmp_path, "hash-mock")
    model = HashEmbedding()
    vector = model.get_text_embedding("bearing")
    cache.put("text", "bearing", vector)
    assert cache.get("text", "bearing") == vector
    assert cache.get("text", "other") is None


def test_llm_cache_avoids_second_call(tmp_path) -> None:
    cache = LlmCache(tmp_path)
    calls = {"n": 0}

    def complete(prompt: str) -> str:
        calls["n"] += 1
        return f"answer:{prompt}"

    first = cached_complete(complete, cache, "same prompt")
    second = cached_complete(complete, cache, "same prompt")
    assert first == second == "answer:same prompt"
    assert calls["n"] == 1
