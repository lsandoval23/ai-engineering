"""AsyncSqliteSaver persistence: same thread remembers, new thread is empty, reopening restores."""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage

from react_agent.agent import ReActAgent
from tests.conftest import scripted_model, tool_call


def _script():
    return [
        tool_call("get_employee_record", {"full_name": "Andrés Muñoz Peña"}, "c1"),
        AIMessage(content="Andrés tiene 5 años de antigüedad."),
        AIMessage(content="Te pregunté por Andrés Muñoz Peña."),
        AIMessage(content="Respuesta tras reiniciar."),
    ]


async def test_same_thread_remembers_across_turns(tools, db_path):
    model = scripted_model(_script())
    async with ReActAgent(model, tools, db_path=db_path) as agent:
        first = await agent.run_turn("t1", "¿Qué antigüedad tiene Andrés Muñoz Peña?")
        second = await agent.run_turn("t1", "¿Por quién te pregunté?")

    assert first.turn_index == 1 and second.turn_index == 2
    # The second call received the full restored history, not just the new message.
    second_call = model.received[-1]
    human_texts = [m.content for m in second_call if isinstance(m, HumanMessage)]
    assert human_texts == ["¿Qué antigüedad tiene Andrés Muñoz Peña?", "¿Por quién te pregunté?"]


async def test_a_new_thread_starts_empty(tools, db_path):
    async with ReActAgent(scripted_model(_script()), tools, db_path=db_path) as agent:
        await agent.run_turn("t1", "Hola")
        assert await agent.history("other-thread") == []


async def test_reopening_the_database_restores_the_history(tools, db_path):
    model = scripted_model(_script())
    async with ReActAgent(model, tools, db_path=db_path) as agent:
        await agent.run_turn("t1", "¿Qué antigüedad tiene Andrés Muñoz Peña?")
        before = await agent.history("t1")

    assert db_path.exists()

    async with ReActAgent(model, tools, db_path=db_path) as reopened:
        restored = await reopened.history("t1")
        assert [m.content for m in restored] == [m.content for m in before]
        third = await reopened.run_turn("t1", "¿Por quién te pregunté?")

    assert third.turn_index == 2
    assert len(model.received[-1]) == 1 + len(before) + 1  # system + restored + new question


async def test_a_fresh_database_supports_delete_and_history_before_any_turn(tools, db_path):
    async with ReActAgent(scripted_model(_script()), tools, db_path=db_path) as agent:
        await agent.delete_thread("never-used")
        assert await agent.history("never-used") == []


async def test_delete_thread_resets_it(tools, db_path):
    async with ReActAgent(scripted_model(_script()), tools, db_path=db_path) as agent:
        await agent.run_turn("t1", "Hola")
        await agent.delete_thread("t1")
        assert await agent.history("t1") == []
