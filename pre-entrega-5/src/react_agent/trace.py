"""ReAct trace: serialise one turn's messages, write them as JSON, and render a readable log."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Sequence

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

from react_agent.schemas import ToolCallRecord, TraceStep, TurnStatus, TurnTrace

logger = logging.getLogger(__name__)

# Observations longer than this are cut in the log (the JSON keeps them whole).
LOG_OBSERVATION_CHARS: int = 400


def message_to_step(message: BaseMessage) -> TraceStep:
    """Map one LangChain message to a trace step.

    ``message.text`` flattens the content-block lists that Gemini and Anthropic return
    into plain text, so every provider yields the same trace shape.
    """
    content = message.text
    if isinstance(message, AIMessage):
        return TraceStep(
            kind="ai",
            content=content,
            tool_calls=[
                ToolCallRecord(id=call.get("id") or "", name=call["name"], args=call["args"])
                for call in message.tool_calls
            ],
        )
    if isinstance(message, ToolMessage):
        return TraceStep(kind="tool", content=content, tool_name=message.name,
                         tool_call_id=message.tool_call_id)
    if isinstance(message, HumanMessage):
        return TraceStep(kind="human", content=content)
    return TraceStep(kind="ai", content=content)


def serialize_turn(
    messages: Sequence[BaseMessage],
    *,
    thread_id: str,
    turn_index: int,
    provider: str,
    model: str,
    user_input: str,
    status: TurnStatus,
    started_at: str,
    finished_at: str,
    final_answer: str | None = None,
) -> TurnTrace:
    """Build the trace of ONE turn from the messages that turn added (not the whole thread)."""
    steps = [message_to_step(message) for message in messages]
    tool_call_count = sum(len(step.tool_calls) for step in steps)
    if final_answer is None:
        last_ai = next((step for step in reversed(steps)
                        if step.kind == "ai" and not step.tool_calls), None)
        final_answer = last_ai.content if last_ai else ""
    return TurnTrace(
        thread_id=thread_id,
        turn_index=turn_index,
        provider=provider,
        model=model,
        user_input=user_input,
        steps=steps,
        final_answer=final_answer,
        tool_call_count=tool_call_count,
        status=status,
        started_at=started_at,
        finished_at=finished_at,
    )


def write_traces(turns: Sequence[TurnTrace], path: Path) -> Path:
    """Write the turns as a UTF-8 JSON array (accents kept readable)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [turn.model_dump(mode="json") for turn in turns]
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    logger.info("Wrote %d turn traces to %s", len(turns), path)
    return path


def _one_line(text: str, limit: int | None = None) -> str:
    flat = " ".join(text.split())
    if limit is not None and len(flat) > limit:
        return flat[: limit - 1] + "…"
    return flat


def format_log(turn: TurnTrace) -> str:
    """Render a turn as REASON / ACT / OBSERVE / ANSWER lines, and emit them at INFO."""
    lines = [
        f"=== thread={turn.thread_id} turn={turn.turn_index} model={turn.provider}:{turn.model} "
        f"status={turn.status} tool_calls={turn.tool_call_count}",
        f"USER     {_one_line(turn.user_input)}",
    ]
    for step in turn.steps:
        if step.kind == "ai" and step.tool_calls:
            if step.content.strip():
                lines.append(f"REASON   {_one_line(step.content)}")
            for call in step.tool_calls:
                args = json.dumps(call.args, ensure_ascii=False)
                lines.append(f"ACT      {call.name}({args})")
        elif step.kind == "tool":
            lines.append(f"OBSERVE  [{step.tool_name}] {_one_line(step.content, LOG_OBSERVATION_CHARS)}")
    lines.append(f"ANSWER   {_one_line(turn.final_answer)}")
    text = "\n".join(lines)
    for line in lines:
        logger.info(line)
    return text
