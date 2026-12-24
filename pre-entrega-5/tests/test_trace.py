"""Trace: per-turn slice, provider block-list normalisation, JSON shape and the readable log."""

from __future__ import annotations

import json

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from react_agent.agent import ReActAgent
from react_agent.schemas import TurnTrace
from react_agent.trace import format_log, message_to_step, serialize_turn, write_traces
from tests.conftest import scripted_model, tool_call


async def test_each_trace_holds_only_its_own_turn(tools, db_path):
    model = scripted_model([
        tool_call("get_employee_record", {"full_name": "Andrés Muñoz Peña"}, "c1"),
        AIMessage(content="Primera respuesta."),
        AIMessage(content="Segunda respuesta."),
    ])
    async with ReActAgent(model, tools, db_path=db_path) as agent:
        first = await agent.run_turn("t", "Primera pregunta")
        second = await agent.run_turn("t", "Segunda pregunta")

    assert [step.kind for step in first.steps] == ["human", "ai", "tool", "ai"]
    assert first.tool_call_count == 1
    assert [step.kind for step in second.steps] == ["human", "ai"]
    assert second.user_input == "Segunda pregunta"
    assert second.final_answer == "Segunda respuesta."
    assert second.tool_call_count == 0


def test_block_list_content_is_normalised_to_text():
    message = AIMessage(content=[{"type": "text", "text": "Consulto la ficha."},
                                 {"type": "text", "text": " Luego busco."}])
    assert message_to_step(message).content == "Consulto la ficha. Luego busco."


def test_written_json_validates_against_turn_trace(tmp_path):
    messages = [
        HumanMessage("¿Antigüedad de Andrés?"),
        tool_call("get_employee_record", {"full_name": "Andrés Muñoz Peña"}, "c1"),
        ToolMessage("antiguedad_anios: 5", tool_call_id="c1", name="get_employee_record"),
        AIMessage(content="Cinco años."),
    ]
    turn = serialize_turn(messages, thread_id="t", turn_index=1, provider="google_genai",
                          model="gemini-flash-latest", user_input="¿Antigüedad de Andrés?",
                          status="ok", started_at="a", finished_at="b")
    path = write_traces([turn], tmp_path / "trace.json")

    raw = path.read_text(encoding="utf-8")
    assert "Andrés" in raw  # ensure_ascii=False keeps accents readable
    loaded = [TurnTrace.model_validate(item) for item in json.loads(raw)]
    assert loaded[0] == turn
    assert loaded[0].steps[1].tool_calls[0].name == "get_employee_record"


def test_format_log_shows_reason_act_observe_answer():
    messages = [
        HumanMessage("¿Antigüedad de Andrés?"),
        tool_call("get_employee_record", {"full_name": "Andrés Muñoz Peña"}, "c1"),
        ToolMessage("antiguedad_anios: 5", tool_call_id="c1", name="get_employee_record"),
        AIMessage(content="Cinco años."),
    ]
    turn = serialize_turn(messages, thread_id="t", turn_index=1, provider="p", model="m",
                          user_input="¿Antigüedad de Andrés?", status="ok",
                          started_at="a", finished_at="b")
    log = format_log(turn)
    assert "REASON   Llamo a get_employee_record." in log
    assert 'ACT      get_employee_record({"full_name": "Andrés Muñoz Peña"})' in log
    assert "OBSERVE  [get_employee_record] antiguedad_anios: 5" in log
    assert "ANSWER   Cinco años." in log
