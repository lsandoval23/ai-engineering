"""recursion_limit: a model that never stops calling tools ends with a handled status."""

from __future__ import annotations

from react_agent.agent import RECURSION_FALLBACK_ANSWER, ReActAgent
from tests.conftest import LoopingChatModel


async def test_endless_tool_loop_returns_recursion_limit_status(tools, db_path):
    async with ReActAgent(LoopingChatModel(), tools, db_path=db_path, recursion_limit=6) as agent:
        turn = await agent.run_turn("loop", "¿Qué antigüedad tiene Andrés?")

    assert turn.status == "recursion_limit"
    assert turn.final_answer == RECURSION_FALLBACK_ANSWER
    # 6 super-steps: agent, tools, agent, tools, agent, tools -> 3 tool calls recorded.
    assert turn.tool_call_count >= 2


async def test_the_configured_limit_is_used_by_default(custom_config_file, tools, db_path):
    custom_config_file(recursion_limit=4)
    async with ReActAgent(LoopingChatModel(), tools, db_path=db_path) as agent:
        assert agent.recursion_limit == 4
        turn = await agent.run_turn("loop", "hola")
    assert turn.status == "recursion_limit"
