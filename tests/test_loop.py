"""Plain-Python agent loop with a fake chat model."""

from __future__ import annotations

import json
from pathlib import Path

from tests.test_tools import FakeTwin, _history

from scada_rag.config import RagConfig
from scada_rag.decline import INSUFFICIENT_EVIDENCE
from scada_rag.loop import AgentLoop
from scada_rag.retrieve import Hit


def _hit() -> Hit:
    return Hit(
        score=1.5,
        doc_title="Gearbox",
        section="Likely causes",
        source="gearbox.md",
        text="Bearing damage or lubrication starvation at the HSS bearing.",
        component="gearbox",
        doc_type="fault",
        chunk_id="gearbox.md#likely_causes#0",
    )


def _config(tmp_path: Path) -> RagConfig:
    db = _history(tmp_path)
    return RagConfig.load(
        embed_mode="mock",
        persist_dir=tmp_path / "chroma",
        history_db=db,
        audit_dir=tmp_path / "runs",
        loop_max_steps=6,
        step_budget_tools=5,
    )


def test_loop_happy_path_two_tools(tmp_path: Path) -> None:
    calls = {"n": 0}

    def chat(messages, tools):
        calls["n"] += 1
        if calls["n"] == 1:
            return {
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "kb.retrieve",
                            "arguments": {"query": "HSS bearing"},
                        }
                    },
                    {
                        "function": {
                            "name": "alarms.query",
                            "arguments": {
                                "sql_template": "recent_for_turbine",
                                "params": {"turbine_id": "T06", "limit": 3},
                            },
                        }
                    },
                ],
            }
        return {
            "content": json.dumps(
                {
                    "causes": [
                        {
                            "cause": "HSS bearing damage",
                            "source": "gearbox.md",
                            "quote": (
                                "Bearing damage or lubrication starvation at the HSS bearing."
                            ),
                            "supporting_signal": "Gear_Bear_Temp_Avg",
                        }
                    ],
                    "next_check": "Read the split.",
                    "confidence": "medium",
                }
            ),
            "tool_calls": [],
        }

    loop = AgentLoop(
        _config(tmp_path),
        chat_fn=chat,
        twin_client=FakeTwin(),
        retrieve_fn=lambda query, config: [_hit()],
        audit_dir=tmp_path / "runs",
    )
    answer = loop.run("HSS bearing temperature high")
    assert answer.status == "grounded"
    assert "kb.retrieve" in answer.tool_names
    assert "alarms.query" in answer.tool_names
    assert answer.causes[0]["source"] == "gearbox.md"


def test_loop_tool_failure_retries(tmp_path: Path) -> None:
    attempts = {"twin": 0}

    class FlakyTwin(FakeTwin):
        def score(self, turbine_id, rows):
            attempts["twin"] += 1
            if attempts["twin"] == 1:
                raise RuntimeError("twin down")
            return super().score(turbine_id, rows)

    def chat(messages, tools):
        tool_msgs = [m for m in messages if m.get("role") == "tool"]
        if not tool_msgs:
            return {
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "twin.score",
                            "arguments": {
                                "turbine": "T06",
                                "window": "2017-10-15T12:00:00Z",
                            },
                        }
                    }
                ],
            }
        return {
            "content": json.dumps(
                {
                    "causes": [
                        {
                            "cause": "HSS bearing damage",
                            "source": "gearbox.md",
                            "quote": (
                                "Bearing damage or lubrication starvation at the HSS bearing."
                            ),
                            "supporting_signal": "Gear_Bear_Temp_Avg",
                        }
                    ],
                    "next_check": "Read residual.",
                    "confidence": "low",
                }
            ),
            "tool_calls": [],
        }

    loop = AgentLoop(
        _config(tmp_path),
        chat_fn=chat,
        twin_client=FlakyTwin(),
        retrieve_fn=lambda query, config: [_hit()],
        audit_dir=tmp_path / "runs",
    )
    answer = loop.run("HSS bearing")
    assert attempts["twin"] == 2
    assert answer.status == "grounded"


def test_loop_stops_at_max_steps(tmp_path: Path) -> None:
    def chat(messages, tools):
        return {
            "content": "",
            "tool_calls": [
                {"function": {"name": "kb.retrieve", "arguments": {"query": "bearing"}}}
            ],
        }

    config = RagConfig.load(
        embed_mode="mock",
        persist_dir=tmp_path / "chroma",
        history_db=_history(tmp_path),
        audit_dir=tmp_path / "runs",
        loop_max_steps=2,
        step_budget_tools=5,
    )
    loop = AgentLoop(
        config,
        chat_fn=chat,
        twin_client=FakeTwin(),
        retrieve_fn=lambda query, config: [_hit()],
        audit_dir=tmp_path / "runs",
    )
    answer = loop.run("bearing")
    assert answer.status == INSUFFICIENT_EVIDENCE
    assert answer.steps == 2
    assert answer.message


def test_loop_refuses_non_whitelist_tool(tmp_path: Path) -> None:
    seen = {"refused": False}

    def chat(messages, tools):
        for message in messages:
            if message.get("role") == "tool" and "not on the whitelist" in str(
                message.get("content")
            ):
                seen["refused"] = True
                return {
                    "content": json.dumps(
                        {"causes": [], "next_check": "", "confidence": "low"}
                    ),
                    "tool_calls": [],
                }
        return {
            "content": "",
            "tool_calls": [
                {"function": {"name": "sql.drop", "arguments": {}}}
            ],
        }

    loop = AgentLoop(
        _config(tmp_path),
        chat_fn=chat,
        twin_client=FakeTwin(),
        retrieve_fn=lambda query, config: [_hit()],
        audit_dir=tmp_path / "runs",
    )
    answer = loop.run("please help")
    assert seen["refused"]
    assert answer.status == INSUFFICIENT_EVIDENCE


def test_loop_declines_before_generation(tmp_path: Path) -> None:
    called = {"chat": False}

    def chat(messages, tools):
        called["chat"] = True
        return {"content": "{}", "tool_calls": []}

    weak = Hit(
        score=-4.0,
        doc_title="T",
        section="Overview",
        source="gearbox.md",
        text="unrelated",
        component="gearbox",
        doc_type="fault",
        chunk_id="gearbox.md#overview#0",
    )
    config = RagConfig.load(
        embed_mode="huggingface",
        persist_dir=tmp_path / "chroma",
        history_db=_history(tmp_path),
        audit_dir=tmp_path / "runs",
        decline_threshold=0.0,
        rerank_mode="mock",
        cache_embeddings=False,
    )
    loop = AgentLoop(
        config,
        chat_fn=chat,
        twin_client=FakeTwin(),
        retrieve_fn=lambda query, config: [weak],
        audit_dir=tmp_path / "runs",
    )
    answer = loop.run("capital of France")
    assert answer.status == INSUFFICIENT_EVIDENCE
    assert not called["chat"]
    assert answer.causes == ()
