"""Scripted demo: multi-step, memory, restart, failure and ambiguity runs, recorded into traces/."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
from datetime import datetime, timezone
from typing import Sequence

from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool

from react_agent.agent import ReActAgent
from react_agent.config import ConfigurationError, get_settings
from react_agent.directory import EmployeeDirectory
from react_agent.knowledge_base import build_knowledge_base
from react_agent.llm import build_chat_model
from react_agent.logging_config import configure_logging
from react_agent.retrieval.index_setup import IndexConfigurationError, KnowledgeBaseNotReadyError
from react_agent.schemas import TurnTrace
from react_agent.tools import build_tools
from react_agent.trace import format_log, write_traces

# Explicit name: run with "python -m", __name__ is "__main__", outside the package logger.
logger = logging.getLogger("react_agent.demo")

# Setup mistakes the user can fix; the entry points print them without a traceback.
STARTUP_ERRORS: tuple[type[Exception], ...] = (
    ConfigurationError, IndexConfigurationError, KnowledgeBaseNotReadyError,
)

DEMO_THREAD_PREFIX: str = "demo-"

# Demo questions (Spanish by design: they are what the end user types).
MULTI_STEP_QUESTION: str = (
    "¿Cuántos días de vacaciones le corresponden este año a Lucía Fernández Ortega "
    "según la política vigente?"
)
MEMORY_QUESTION: str = "¿Y a Andrés Muñoz Peña?"
RESTART_QUESTION: str = (
    "Recuérdame: ¿por qué persona te pregunté al principio de esta conversación y "
    "cuántos días le correspondían?"
)
FAILURE_QUESTION: str = "¿Puede Ramiro Benítez teletrabajar tres días a la semana?"
AMBIGUITY_QUESTION: str = "¿Puede Lucía teletrabajar?"


def build_runtime() -> tuple[BaseChatModel, list[BaseTool]]:
    """The configured chat model and the real tools (knowledge base + HR directory)."""
    settings = get_settings()
    model = build_chat_model()
    directory = EmployeeDirectory.from_json(settings.employee_directory_file)
    logger.info("Loading the knowledge base (documents, Pinecone, embedding model)...")
    started = time.perf_counter()
    tools = build_tools(build_knowledge_base(), directory)
    logger.info("Knowledge base ready in %.1fs", time.perf_counter() - started)
    return model, tools


class DemoAborted(RuntimeError):
    """A turn ended with status "error", so the remaining scenarios would fail as well."""


def _print_turn(title: str, turn: TurnTrace, log_lines: list[str]) -> None:
    text = format_log(turn)
    log_lines.extend([f"# {title}", text, ""])
    print(f"\n# {title}\n{text}", flush=True)
    if turn.status == "error":
        raise DemoAborted(f"{title}: {turn.final_answer}")


async def run_demo(keep_db: bool = False) -> list[TurnTrace]:
    """Run the five scenarios and write ``traces/demo_<timestamp>.{json,log}``."""
    settings = get_settings()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    main_thread = f"{DEMO_THREAD_PREFIX}{stamp}"
    failure_thread = f"{main_thread}-failure"
    ambiguity_thread = f"{main_thread}-ambiguity"
    model, tools = build_runtime()

    turns: list[TurnTrace] = []
    log_lines: list[str] = []

    async with ReActAgent(model, tools) as agent:
        if not keep_db:
            # A fresh id per run already isolates the demo; deleting first also keeps a
            # rerun with the same id (same second) from inheriting a stale thread.
            for thread in (main_thread, failure_thread, ambiguity_thread):
                await agent.delete_thread(thread)

        # 1. Multi-step: directory + knowledge base in one turn.
        turn = await agent.run_turn(main_thread, MULTI_STEP_QUESTION)
        turns.append(turn)
        _print_turn("1. Multi-step turn", turn, log_lines)
        verdict = "PASS" if turn.tool_call_count >= 2 else "FAIL"
        check_line = f"CHECK turn 1 tool calls: {turn.tool_call_count} (expected >= 2): {verdict}"
        print(check_line)
        log_lines.append(check_line)
        if verdict == "FAIL":
            logger.warning(check_line)

        # 2. Memory: only understandable with turn 1's context.
        turn = await agent.run_turn(main_thread, MEMORY_QUESTION)
        turns.append(turn)
        _print_turn("2. Memory turn (same thread_id)", turn, log_lines)

    # 3. Restart: a new process would see exactly this, a fresh agent on the same DB.
    async with ReActAgent(model, tools) as agent:
        restored = await agent.history(main_thread)
        restored_line = f"Restored {len(restored)} messages for thread {main_thread} after reopening the DB"
        print(f"\n{restored_line}")
        log_lines.append(restored_line)
        turn = await agent.run_turn(main_thread, RESTART_QUESTION)
        turns.append(turn)
        _print_turn("3. Restart check (reopened AsyncSqliteSaver)", turn, log_lines)

        # 4. Failure path: an employee who does not exist.
        turn = await agent.run_turn(failure_thread, FAILURE_QUESTION)
        turns.append(turn)
        _print_turn("4. Failure path (unknown employee, new thread)", turn, log_lines)

        # 5. Ambiguity path: a first name shared by two employees.
        turn = await agent.run_turn(ambiguity_thread, AMBIGUITY_QUESTION)
        turns.append(turn)
        _print_turn("5. Ambiguity path (first name only, new thread)", turn, log_lines)

    json_path = write_traces(turns, settings.trace_path / f"demo_{stamp}.json")
    log_path = settings.trace_path / f"demo_{stamp}.log"
    log_path.write_text("\n".join(log_lines), encoding="utf-8")
    print(f"\nTraces written to {json_path} and {log_path}")
    return turns


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Command-line flags of ``python -m react_agent.demo``."""
    parser = argparse.ArgumentParser(description="Run the scripted ReAct demo and record its traces.")
    parser.add_argument("--keep-db", action="store_true",
                        help="do not delete the demo threads before running")
    parser.add_argument("--quiet", action="store_true",
                        help="hide the progress logs of model and tool calls")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Entry point: ``python -m react_agent.demo [--keep-db] [--quiet]``."""
    args = parse_args(argv)
    configure_logging(quiet=args.quiet)
    try:
        asyncio.run(run_demo(keep_db=args.keep_db))
    except STARTUP_ERRORS as exc:
        sys.exit(f"Cannot start the agent: {exc}")
    except DemoAborted as exc:
        sys.exit(f"\nDemo stopped, no trace files written. {exc}")


if __name__ == "__main__":
    main()
