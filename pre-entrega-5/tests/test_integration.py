"""Opt-in end-to-end checks against Pinecone and the real LLM (pytest -m integration)."""

from __future__ import annotations

import os
import time

import pytest

from react_agent.config import get_model_spec, get_settings

pytestmark = pytest.mark.integration


def _require(*env_vars: str) -> None:
    get_settings()  # loads .env
    missing = [name for name in env_vars if not os.getenv(name)]
    if missing:
        pytest.skip(f"missing {', '.join(missing)}")


def test_ingest_twice_leaves_the_vector_count_unchanged():
    _require("PINECONE_API_KEY")
    from react_agent.retrieval.index_setup import ensure_index
    from react_agent.retrieval.ingest import ingest

    settings = get_settings()
    index = ensure_index()

    def count() -> int:
        stats = index.describe_index_stats()
        namespaces = stats["namespaces"] if isinstance(stats, dict) else stats.namespaces
        entry = namespaces.get(settings.namespace)
        if entry is None:
            return 0
        return entry["vector_count"] if isinstance(entry, dict) else entry.vector_count

    first_total = ingest(index=index)
    time.sleep(10)  # serverless stats are eventually consistent
    after_first = count()
    ingest(index=index)
    time.sleep(10)
    after_second = count()

    assert after_first == first_total
    assert after_second == after_first


async def test_demo_turn_one_makes_at_least_two_tool_calls(tmp_path):
    settings = get_settings()
    _require("PINECONE_API_KEY", get_model_spec(settings.llm_provider).api_key_env)
    from react_agent.agent import ReActAgent
    from react_agent.demo import MULTI_STEP_QUESTION, build_runtime

    model, tools = build_runtime()
    async with ReActAgent(model, tools, db_path=tmp_path / "agent.sqlite") as agent:
        turn = await agent.run_turn("integration", MULTI_STEP_QUESTION)

    assert turn.status == "ok"
    assert turn.tool_call_count >= 2
    names = [call.name for step in turn.steps for call in step.tool_calls]
    assert "get_employee_record" in names and "search_knowledge_base" in names
    assert "politica_vacaciones" in turn.final_answer
