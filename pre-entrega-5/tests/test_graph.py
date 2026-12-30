"""Graph shape and a scripted two-tool ReAct run through the real tools."""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.messages.utils import count_tokens_approximately
from langgraph.checkpoint.memory import InMemorySaver

from react_agent.graph import CUT_MARKER, build_graph, build_window
from react_agent.prompts import SYSTEM_PROMPT
from tests.conftest import scripted_model, tool_call

TWO_TOOL_SCRIPT = [
    tool_call("get_employee_record", {"full_name": "Lucía Fernández Ortega"}, "call-1"),
    tool_call("search_knowledge_base", {"query": "días de vacaciones por antigüedad"}, "call-2"),
    AIMessage(content="Le corresponden veintiocho jornadas (source: politica_vacaciones.md)."),
]


def test_graph_has_agent_and_tools_nodes_and_the_loop_edges(tools):
    graph = build_graph(scripted_model([]), tools).compile().get_graph()

    assert set(graph.nodes) - {"__start__", "__end__"} == {"agent", "tools"}
    edges = {(edge.source, edge.target) for edge in graph.edges}
    assert ("__start__", "agent") in edges
    assert ("tools", "agent") in edges
    assert ("agent", "tools") in edges
    assert ("agent", "__end__") in edges


async def test_scripted_two_tool_run_produces_two_observations_and_ends(tools):
    model = scripted_model(TWO_TOOL_SCRIPT)
    app = build_graph(model, tools).compile(checkpointer=InMemorySaver())

    result = await app.ainvoke(
        {"messages": [HumanMessage("¿Cuántos días de vacaciones tiene Lucía Fernández Ortega?")]},
        {"configurable": {"thread_id": "t"}, "recursion_limit": 10},
    )

    tool_messages = [m for m in result["messages"] if isinstance(m, ToolMessage)]
    assert [m.name for m in tool_messages] == ["get_employee_record", "search_knowledge_base"]
    assert "antiguedad_anios_hoy: 10" in tool_messages[0].content
    assert "politica_vacaciones.md" in tool_messages[1].content
    assert result["messages"][-1].content.startswith("Le corresponden")


async def test_system_prompt_is_sent_but_never_stored(tools):
    model = scripted_model(TWO_TOOL_SCRIPT)
    app = build_graph(model, tools).compile(checkpointer=InMemorySaver())

    result = await app.ainvoke({"messages": [HumanMessage("Hola")]},
                               {"configurable": {"thread_id": "t"}, "recursion_limit": 10})

    assert not any(isinstance(m, SystemMessage) for m in result["messages"])
    assert all(isinstance(call[0], SystemMessage) and call[0].content == SYSTEM_PROMPT
               for call in model.received)
    # One system prompt per call, never duplicated.
    assert all(sum(isinstance(m, SystemMessage) for m in call) == 1 for call in model.received)


async def test_long_history_is_trimmed_before_the_model_call(custom_config_file, tools):
    custom_config_file(max_context_tokens=600)
    model = scripted_model([AIMessage(content="ok")])
    app = build_graph(model, tools).compile(checkpointer=InMemorySaver())
    history = []
    for i in range(30):
        history += [HumanMessage(f"pregunta {i} " + "relleno " * 40), AIMessage(f"respuesta {i}")]

    result = await app.ainvoke({"messages": history + [HumanMessage("última")]},
                               {"configurable": {"thread_id": "t"}, "recursion_limit": 10})

    sent = model.received[0]
    assert len(sent) < len(history)
    assert isinstance(sent[1], HumanMessage)  # window starts on a human turn
    assert sent[-1].content == "última"
    # The stored state keeps everything.
    assert len(result["messages"]) == len(history) + 2


async def test_unexpected_tool_exception_becomes_a_tool_message(tools):
    from langchain_core.tools import tool

    @tool
    async def exploding_tool(text: str) -> str:
        """Herramienta de prueba que siempre falla."""
        raise RuntimeError("boom")

    model = scripted_model([tool_call("exploding_tool", {"text": "x"}, "c1"), AIMessage(content="fin")])
    app = build_graph(model, [*tools, exploding_tool]).compile(checkpointer=InMemorySaver())

    result = await app.ainvoke({"messages": [HumanMessage("prueba")]},
                               {"configurable": {"thread_id": "t"}, "recursion_limit": 10})

    tool_message = next(m for m in result["messages"] if isinstance(m, ToolMessage))
    assert tool_message.status == "error"
    assert result["messages"][-1].content == "fin"


def test_an_oversized_tool_output_is_shortened_and_the_question_kept():
    messages = [
        HumanMessage("vieja"), AIMessage("respuesta vieja"),
        HumanMessage("¿Cuántos días?"),
        tool_call("search_knowledge_base", {"query": "días"}, "c1"),
        ToolMessage("x" * 40_000, tool_call_id="c1", name="search_knowledge_base"),
    ]
    window = build_window(messages, max_tokens=2_000)

    assert [type(m) for m in window] == [SystemMessage, HumanMessage, AIMessage, ToolMessage]
    assert window[1].content == "¿Cuántos días?"
    assert window[3].content.endswith(CUT_MARKER) and window[3].tool_call_id == "c1"
    assert count_tokens_approximately(window) <= 2_000
    assert len(messages[4].content) == 40_000  # the stored history is untouched


def test_an_oversized_question_is_shortened_instead_of_dropped():
    window = build_window([HumanMessage("pregunta " * 8_000)], max_tokens=2_000)
    assert len(window) == 2 and window[1].content.startswith("pregunta")
    assert count_tokens_approximately(window) <= 2_000
