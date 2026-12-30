"""Model failures end the turn with a clear answer, and slow calls are visible in the logs."""

from __future__ import annotations

import asyncio
import logging

import pytest
from langchain_core.exceptions import ModelRateLimitError
from langchain_core.messages import AIMessage

from react_agent import demo
from react_agent.agent import (
    ERROR_FALLBACK_ANSWER,
    QUOTA_FALLBACK_ANSWER,
    TIMEOUT_FALLBACK_ANSWER,
    ReActAgent,
)
from react_agent.logging_config import log_call
from tests.conftest import ScriptedChatModel, scripted_model, tool_call


class FailingChatModel(ScriptedChatModel):
    """Raises the given exception on every call."""

    error: Exception

    async def ainvoke(self, input, config=None, **kwargs):
        raise self.error


class SdkStatusError(Exception):
    """Shaped like the OpenAI and Anthropic SDK errors, which carry ``status_code``."""

    status_code = 429


def failing_model(error: Exception) -> FailingChatModel:
    return FailingChatModel(messages=iter([]), error=error)


@pytest.mark.parametrize(
    ("error", "answer"),
    [
        (ModelRateLimitError("limit: 20 per day"), QUOTA_FALLBACK_ANSWER),
        (SdkStatusError("rate limited"), QUOTA_FALLBACK_ANSWER),
        (TimeoutError(), TIMEOUT_FALLBACK_ANSWER),
        (RuntimeError("boom"), ERROR_FALLBACK_ANSWER),
    ],
)
async def test_model_failure_ends_the_turn_with_its_own_answer(tools, db_path, error, answer):
    async with ReActAgent(failing_model(error), tools, db_path=db_path) as agent:
        turn = await agent.run_turn("t", "hola")
    assert turn.status == "error"
    assert turn.final_answer == answer


async def test_quota_error_logs_the_provider_message(tools, db_path, caplog):
    model = failing_model(ModelRateLimitError("limit: 20 per day"))
    async with ReActAgent(model, tools, db_path=db_path) as agent:
        await agent.run_turn("t", "hola")
    assert "quota exceeded" in caplog.text and "limit: 20 per day" in caplog.text


async def test_every_model_and_tool_call_is_logged(tools, db_path, caplog):
    caplog.set_level(logging.INFO, logger="react_agent")
    model = scripted_model([
        tool_call("get_employee_record", {"full_name": "Andrés Muñoz Peña"}, "c1"),
        AIMessage(content="Cinco años."),
    ])
    async with ReActAgent(model, tools, db_path=db_path) as agent:
        await agent.run_turn("t", "¿Antigüedad de Andrés?")

    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith(("-->", "<--"))]
    assert len(lines) == 6  # start and end of: model, tool, model
    assert "requests get_employee_record" in lines[1]
    assert "tool get_employee_record" in lines[2] and "found E-103" in lines[3]
    assert "final answer" in lines[5]


async def test_a_pending_call_logs_a_heartbeat_that_stops_with_it(caplog):
    logger = logging.getLogger("react_agent.test")
    caplog.set_level(logging.INFO, logger="react_agent")
    async with log_call(logger, "slow call", 0.02, "hint"):
        await asyncio.sleep(0.15)
    beats = caplog.text.count("still waiting")
    assert beats >= 2 and "(hint)" in caplog.text
    await asyncio.sleep(0.06)
    assert caplog.text.count("still waiting") == beats


async def test_an_interrupted_call_is_logged_as_failed(caplog):
    logger = logging.getLogger("react_agent.test")
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.02), log_call(logger, "stuck call", 5):
            await asyncio.sleep(1)
    assert "stuck call failed after" in caplog.text


def test_demo_stops_with_a_clear_message_when_a_turn_fails(custom_config_file, tools, tmp_path, monkeypatch):
    custom_config_file(checkpoint_db_path=str(tmp_path / "a.sqlite"), trace_dir=str(tmp_path / "traces"))
    model = failing_model(ModelRateLimitError("limit"))
    monkeypatch.setattr(demo, "build_runtime", lambda: (model, tools))
    monkeypatch.setattr(demo, "configure_logging", lambda quiet: None)

    with pytest.raises(SystemExit) as excinfo:
        demo.main([])

    assert QUOTA_FALLBACK_ANSWER in str(excinfo.value)
    assert not (tmp_path / "traces").exists()
