"""Interactive chat with the agent on one thread_id; the conversation survives restarts."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import threading
import uuid
from typing import Sequence

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

from react_agent.agent import ReActAgent
from react_agent.demo import STARTUP_ERRORS, build_runtime
from react_agent.logging_config import configure_logging
from react_agent.trace import format_log

# Conventional exit code of a program stopped with Ctrl+C.
INTERRUPTED_EXIT_CODE: int = 130
EXIT_WORDS: frozenset[str] = frozenset({"exit", "quit", "salir"})


def render_history(messages: Sequence[BaseMessage]) -> str:
    """Readable view of a restored conversation."""
    lines: list[str] = []
    for message in messages:
        if isinstance(message, HumanMessage):
            lines.append(f"you   > {message.text}")
        elif isinstance(message, ToolMessage):
            lines.append(f"tool  [{message.name}] {' '.join(message.text.split())[:160]}")
        elif isinstance(message, AIMessage):
            if message.tool_calls:
                calls = ", ".join(call["name"] for call in message.tool_calls)
                lines.append(f"agent (calls {calls}) {message.text}".rstrip())
            else:
                lines.append(f"agent > {message.text}")
    return "\n".join(lines)


async def read_line(prompt: str) -> str:
    """Read a line from stdin without blocking the event loop.

    A daemon thread rather than ``asyncio.to_thread``: asyncio waits for its own worker
    threads on exit, so Ctrl+C would hang until the user pressed Enter.
    """
    loop = asyncio.get_running_loop()
    future: asyncio.Future[str] = loop.create_future()

    def deliver(line: str | None, error: BaseException | None) -> None:
        if future.done():
            return
        if error is not None:
            future.set_exception(error)
        else:
            future.set_result(line or "")

    def worker() -> None:
        line, error = None, None
        try:
            line = input(prompt)
        except (EOFError, KeyboardInterrupt, OSError, ValueError):
            error = EOFError()
        try:
            loop.call_soon_threadsafe(deliver, line, error)
        except RuntimeError:
            pass  # The loop is already closed: the program is exiting.

    threading.Thread(target=worker, name="stdin-reader", daemon=True).start()
    return await future


async def chat(thread_id: str, show_history: bool) -> None:
    """Read lines from stdin and answer each one on the thread."""
    model, tools = build_runtime()
    async with ReActAgent(model, tools) as agent:
        history = await agent.history(thread_id)
        print(f"Thread {thread_id}: {len(history)} stored messages. Type 'exit' to quit.")
        if show_history and history:
            print(render_history(history))
        while True:
            try:
                user_input = await read_line("you > ")
            except EOFError:
                break
            if not user_input.strip():
                continue
            if user_input.strip().lower() in EXIT_WORDS:
                break
            turn = await agent.run_turn(thread_id, user_input)
            print(f"agent > {turn.final_answer}\n")
            print(format_log(turn), end="\n\n")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Command-line flags of ``python -m react_agent.cli``."""
    parser = argparse.ArgumentParser(description="Chat with the ReAct agent on a persistent thread.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--thread", help="thread_id to resume or create")
    group.add_argument("--new", action="store_true", help="start a new thread with a random UUID")
    parser.add_argument("--history", action="store_true", help="print the restored conversation first")
    parser.add_argument("--quiet", action="store_true",
                        help="hide the progress logs of model and tool calls")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Entry point: ``python -m react_agent.cli --thread <id> [--history]`` or ``--new``."""
    args = parse_args(argv)
    configure_logging(quiet=args.quiet)
    thread_id = args.thread or f"cli-{uuid.uuid4()}"
    try:
        asyncio.run(chat(thread_id, args.history))
    except STARTUP_ERRORS as exc:
        sys.exit(f"Cannot start the agent: {exc}")
    except KeyboardInterrupt:
        # asyncio.run has already closed the database. The reader thread may still hold
        # stdin, which makes a normal interpreter shutdown abort, so exit directly.
        print("\nInterrupted.", flush=True)
        sys.stderr.flush()
        os._exit(INTERRUPTED_EXIT_CODE)


if __name__ == "__main__":
    main()
