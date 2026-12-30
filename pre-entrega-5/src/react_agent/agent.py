"""ReActAgent: compiles the graph with AsyncSqliteSaver and runs one traced turn per call."""

from __future__ import annotations

import logging
from contextlib import AsyncExitStack
from datetime import datetime, timezone
from pathlib import Path
from types import TracebackType
from typing import Any

from langchain_core.exceptions import ModelRateLimitError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.errors import GraphRecursionError
from langgraph.graph.state import CompiledStateGraph

from react_agent.config import get_settings
from react_agent.graph import TOOLS_NODE, build_graph
from react_agent.schemas import TurnTrace
from react_agent.trace import serialize_turn

logger = logging.getLogger(__name__)

RECURSION_FALLBACK_ANSWER: str = (
    "No he podido completar la consulta dentro del límite de pasos permitido. "
    "Por favor, reformula la pregunta o divídela en partes más concretas."
)
ERROR_FALLBACK_ANSWER: str = (
    "Se produjo un error al procesar la consulta. Inténtalo de nuevo en unos minutos."
)

QUOTA_FALLBACK_ANSWER: str = (
    "Se ha agotado la cuota del proveedor del modelo (demasiadas peticiones por minuto o por "
    "día). Espera un minuto y vuelve a intentarlo; si continúa, cambia de modelo con LLM_MODEL "
    "o de proveedor con LLM_PROVIDER en .env."
)
TIMEOUT_FALLBACK_ANSWER: str = (
    "El modelo no respondió a tiempo. Inténtalo de nuevo en unos minutos."
)
INTERRUPTED_TOOL_RESULT: str = "ERROR: la consulta se interrumpió antes de obtener el resultado."
HTTP_TOO_MANY_REQUESTS: int = 429
# Google's message names the exact limit and the retry delay; longer texts are cut in the log.
PROVIDER_MESSAGE_CHARS: int = 700


def is_quota_error(exc: BaseException) -> bool:
    """Whether the provider rejected the call for quota or rate limit (HTTP 429)."""
    return (
        isinstance(exc, ModelRateLimitError)
        or getattr(exc, "status_code", None) == HTTP_TOO_MANY_REQUESTS
    )


def is_timeout_error(exc: BaseException) -> bool:
    """Whether the call timed out; SDKs use their own classes, all named ``...Timeout...``."""
    return isinstance(exc, TimeoutError) or "Timeout" in type(exc).__name__


def utc_now() -> str:
    """Current UTC time in ISO 8601."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def unanswered_tool_calls(messages: list[BaseMessage]) -> list[ToolMessage]:
    """Placeholder results for the tool calls that an interrupted turn left without one."""
    answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    last_ai = next((m for m in reversed(messages) if isinstance(m, AIMessage)), None)
    if last_ai is None:
        return []
    return [
        ToolMessage(INTERRUPTED_TOOL_RESULT, tool_call_id=call["id"], name=call["name"], status="error")
        for call in last_ai.tool_calls
        if call["id"] not in answered
    ]


class ReActAgent:
    """Async context manager owning the SQLite checkpointer and the compiled graph.

    The model and tools are injected, so tests pass scripted fakes; the demo and the
    CLI pass the configured chat model and the real tools.
    """

    def __init__(
        self,
        model: BaseChatModel,
        tools: list[BaseTool],
        *,
        db_path: Path | None = None,
        provider: str | None = None,
        model_name: str | None = None,
        recursion_limit: int | None = None,
    ) -> None:
        settings = get_settings()
        self._model = model
        self._tools = tools
        self.db_path = db_path or settings.checkpoint_db_file
        self.provider = provider or settings.llm_provider
        self.model_name = model_name or settings.llm_model
        self.recursion_limit = recursion_limit or settings.recursion_limit
        self._stack: AsyncExitStack | None = None
        self._saver: AsyncSqliteSaver | None = None
        self._app: CompiledStateGraph | None = None

    async def __aenter__(self) -> "ReActAgent":
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._stack = AsyncExitStack()
        self._saver = await self._stack.enter_async_context(
            AsyncSqliteSaver.from_conn_string(str(self.db_path))
        )
        # Create the tables now: on a brand-new file they would otherwise appear only
        # with the first checkpoint, and delete_thread or history would fail before it.
        await self._saver.setup()
        self._app = build_graph(self._model, self._tools).compile(checkpointer=self._saver)
        logger.info("Agent ready: checkpoints in %s, recursion_limit=%d",
                    self.db_path, self.recursion_limit)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._stack is not None:
            await self._stack.aclose()
        self._stack = None
        self._saver = None
        self._app = None

    @property
    def app(self) -> CompiledStateGraph:
        """The compiled graph; available only inside ``async with``."""
        if self._app is None:
            raise RuntimeError("ReActAgent must be used inside 'async with'")
        return self._app

    @staticmethod
    def _config(thread_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": thread_id}}

    async def history(self, thread_id: str) -> list[BaseMessage]:
        """The thread's stored messages, restored from the checkpoint database."""
        snapshot = await self.app.aget_state(self._config(thread_id))
        return list(snapshot.values.get("messages", []))

    async def delete_thread(self, thread_id: str) -> None:
        """Delete every checkpoint of a thread."""
        if self._saver is None:
            raise RuntimeError("ReActAgent must be used inside 'async with'")
        await self._saver.adelete_thread(thread_id)
        logger.info("Deleted thread %r", thread_id)

    async def _repair_interrupted_turn(self, thread_id: str) -> None:
        """Answer pending tool calls, so the next question does not follow an open one.

        Providers reject a conversation where a tool call has no result, which would make
        every later turn of the thread fail.
        """
        placeholders = unanswered_tool_calls(await self.history(thread_id))
        if placeholders:
            logger.warning("Thread %r had %d unanswered tool calls from an interrupted turn",
                           thread_id, len(placeholders))
            await self.app.aupdate_state(self._config(thread_id), {"messages": placeholders},
                                         as_node=TOOLS_NODE)

    async def run_turn(self, thread_id: str, user_input: str) -> TurnTrace:
        """Send one user message on a thread and return the trace of this turn only."""
        started_at = utc_now()
        await self._repair_interrupted_turn(thread_id)
        previous = await self.history(thread_id)
        turn_index = sum(1 for message in previous if isinstance(message, HumanMessage)) + 1
        config: dict[str, Any] = {**self._config(thread_id), "recursion_limit": self.recursion_limit}

        status = "ok"
        final_answer: str | None = None
        try:
            result = await self.app.ainvoke({"messages": [HumanMessage(user_input)]}, config)
            messages: list[BaseMessage] = result["messages"]
        except GraphRecursionError:
            # The checkpoint up to the last completed step is already saved.
            messages = await self.history(thread_id)
            last = messages[-1]
            # LangGraph also raises when the answer lands exactly on the last allowed step.
            if not (isinstance(last, AIMessage) and not last.tool_calls):
                logger.warning("Thread %r hit recursion_limit=%d", thread_id, self.recursion_limit)
                status = "recursion_limit"
                final_answer = RECURSION_FALLBACK_ANSWER
        except Exception as exc:  # noqa: BLE001 - provider/network failure: record it in the trace
            status = "error"
            if is_quota_error(exc):
                logger.error("%s quota exceeded for model %s: %s", self.provider, self.model_name,
                             str(exc)[:PROVIDER_MESSAGE_CHARS])
                final_answer = QUOTA_FALLBACK_ANSWER
            elif is_timeout_error(exc):
                logger.error("%s model %s timed out", self.provider, self.model_name)
                final_answer = TIMEOUT_FALLBACK_ANSWER
            else:
                logger.exception("Turn failed on thread %r", thread_id)
                final_answer = ERROR_FALLBACK_ANSWER
            messages = await self.history(thread_id)

        new_messages = messages[len(previous):]
        return serialize_turn(
            new_messages,
            thread_id=thread_id,
            turn_index=turn_index,
            provider=self.provider,
            model=self.model_name,
            user_input=user_input,
            status=status,  # type: ignore[arg-type]
            started_at=started_at,
            finished_at=utc_now(),
            final_answer=final_answer,
        )
