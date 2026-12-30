"""The ReAct StateGraph: an `agent` node (LLM with bound tools) and a `tools` node (ToolNode)."""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
    trim_messages,
)
from langchain_core.messages.utils import count_tokens_approximately
from langchain_core.tools import BaseTool
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from react_agent.config import get_settings
from react_agent.logging_config import log_call
from react_agent.prompts import SYSTEM_PROMPT

logger = logging.getLogger(__name__)

AGENT_NODE: str = "agent"
# tools_condition returns the literal "tools", so the node needs this exact name.
TOOLS_NODE: str = "tools"
# Appended to a text shortened to fit the context window (Spanish: the model reads it).
CUT_MARKER: str = "… [texto recortado]"
MIN_CUT_CHARS: int = 200


def describe_response(message: AIMessage) -> str:
    """One-line summary of a model reply for the logs: requested tools or answer, and tokens."""
    if message.tool_calls:
        outcome = "requests " + ", ".join(call["name"] for call in message.tool_calls)
    else:
        outcome = "final answer"
    usage = message.usage_metadata
    return f"{outcome}, {usage['total_tokens']} tokens" if usage else outcome


def _shorten(message: BaseMessage, limit: int) -> BaseMessage:
    if len(message.text) <= limit:
        return message
    return message.model_copy(update={"content": message.text[:limit] + CUT_MARKER})


def build_window(messages: list[AnyMessage], max_tokens: int) -> list[BaseMessage]:
    """The system prompt plus as much recent history as fits, always with the current question.

    Older turns are dropped first. When the current turn alone is too long, its tool
    outputs are shortened, and then the question itself, instead of being dropped.
    """
    system = SystemMessage(SYSTEM_PROMPT)
    window = trim_messages(
        [system, *messages],
        max_tokens=max_tokens,
        token_counter="approximate",
        strategy="last",
        # Never start the window on an orphan ToolMessage; providers reject it.
        start_on="human",
        include_system=True,
    )
    if any(isinstance(message, HumanMessage) for message in window):
        return window

    question = max(i for i, message in enumerate(messages) if isinstance(message, HumanMessage))
    turn: list[BaseMessage] = [system, *messages[question:]]
    for kind in (ToolMessage, HumanMessage):
        limit = max((len(m.text) for m in turn if isinstance(m, kind)), default=0)
        while count_tokens_approximately(turn) > max_tokens and limit > MIN_CUT_CHARS:
            limit = max(limit // 2, MIN_CUT_CHARS)
            turn = [_shorten(m, limit) if isinstance(m, kind) else m for m in turn]
    logger.warning("The current turn exceeds max_context_tokens=%d; long texts were shortened",
                   max_tokens)
    return turn


class AgentState(MessagesState):
    """Conversation state: only the message list, reduced with add_messages (inherited).

    Clients, connections and the system prompt are deliberately absent: everything here
    is serialised into every checkpoint.
    """


def build_graph(model: BaseChatModel, tools: list[BaseTool]) -> StateGraph:
    """Build the uncompiled ReAct graph; the caller compiles it with its checkpointer.

    The model alone decides whether to call a tool: ``tools_condition`` routes to
    ``tools`` when the last AI message has tool calls and to END otherwise.
    """
    settings = get_settings()
    max_context_tokens = settings.max_context_tokens
    waiting_hint = (
        f"slow provider or silent retry; timeout {settings.llm_timeout_seconds:.0f}s per attempt, "
        f"max_retries={settings.llm_max_retries}"
    )
    bound_model = model.bind_tools(tools)

    async def call_model(state: AgentState) -> dict[str, Any]:
        """Reason: send the system prompt plus the trimmed history to the bound model."""
        # Prepended at call time and never stored, so it is never trimmed or duplicated.
        window = build_window(state["messages"], max_context_tokens)
        label = f"LLM call ({len(window)} messages)"
        async with log_call(logger, label, settings.wait_log_interval_seconds, waiting_hint) as call:
            response = await bound_model.ainvoke(window)
            call.detail = describe_response(response)
        return {"messages": [response]}

    graph = StateGraph(AgentState)
    graph.add_node(AGENT_NODE, call_model)
    # Unexpected exceptions become a ToolMessage the model can react to, instead of
    # aborting the run; expected failures are already ERROR strings inside the tools.
    graph.add_node(TOOLS_NODE, ToolNode(tools, handle_tool_errors=True))
    graph.add_edge(START, AGENT_NODE)
    graph.add_conditional_edges(AGENT_NODE, tools_condition)
    graph.add_edge(TOOLS_NODE, AGENT_NODE)
    return graph
