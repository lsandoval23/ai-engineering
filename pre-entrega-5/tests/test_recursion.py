"""recursion_limit: a model that never stops calling tools ends with a handled status."""

from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from react_agent.agent import INTERRUPTED_TOOL_RESULT, RECURSION_FALLBACK_ANSWER, ReActAgent
from tests.conftest import LoopingChatModel, scripted_model, tool_call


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


async def test_an_answer_on_the_last_allowed_step_is_kept(tools, db_path):
    model = scripted_model([
        tool_call("get_employee_record", {"full_name": "Andrés Muñoz Peña"}, "c1"),
        AIMessage(content="Cinco años."),
    ])
    async with ReActAgent(model, tools, db_path=db_path, recursion_limit=3) as agent:
        turn = await agent.run_turn("t", "¿Antigüedad de Andrés?")
    assert turn.status == "ok"
    assert turn.final_answer == "Cinco años."


@pytest.mark.parametrize("limit", [3, 5])
async def test_the_thread_stays_usable_after_a_turn_cut_at_a_tool_call(tools, db_path, limit):
    async with ReActAgent(LoopingChatModel(), tools, db_path=db_path, recursion_limit=limit) as agent:
        assert (await agent.run_turn("t", "primera")).status == "recursion_limit"
        assert (await agent.history("t"))[-1].tool_calls  # left without a result

    model = scripted_model([AIMessage(content="ok")])
    async with ReActAgent(model, tools, db_path=db_path) as agent:
        turn = await agent.run_turn("t", "segunda")

    assert turn.status == "ok" and turn.turn_index == 2
    assert [step.kind for step in turn.steps] == ["human", "ai"]
    sent = model.received[0]
    assert isinstance(sent[-1], HumanMessage) and isinstance(sent[-2], ToolMessage)
    assert sent[-2].content == INTERRUPTED_TOOL_RESULT
    requested = {call["id"] for m in sent if isinstance(m, AIMessage) for call in m.tool_calls}
    assert requested == {m.tool_call_id for m in sent if isinstance(m, ToolMessage)}
