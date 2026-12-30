"""Logging: console setup for the entry points, and progress logs around slow awaited calls."""

from __future__ import annotations

import asyncio
import logging
import sys
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import AsyncIterator

PACKAGE_LOGGER: str = "react_agent"
# format_log() emits every trace line through this logger; the entry points already
# print them, so it stays quiet on the console to avoid showing each line twice.
TRACE_LOGGER: str = "react_agent.trace"


def configure_logging(quiet: bool = False) -> None:
    """Send this package's INFO logs to stderr, or warnings only when ``quiet``.

    Third-party libraries stay at WARNING. Both streams are switched to UTF-8, because
    Spanish text on a Windows console would otherwise raise cp1252 encode errors.
    """
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stderr,
    )
    logging.getLogger(PACKAGE_LOGGER).setLevel(logging.WARNING if quiet else logging.INFO)
    logging.getLogger(TRACE_LOGGER).setLevel(logging.WARNING)


@dataclass
class CallLog:
    """Handle yielded by log_call; set ``detail`` to describe the result in the final line."""

    detail: str = ""


@asynccontextmanager
async def log_call(
    logger: logging.Logger, label: str, interval_seconds: float, waiting_hint: str = ""
) -> AsyncIterator[CallLog]:
    """Log the start, the end and the duration of an awaited call, and a heartbeat meanwhile.

    The heartbeat repeats every ``interval_seconds`` while the call is pending, so a
    freeze shows which call is stuck and for how long.
    """
    started = time.perf_counter()
    hint = f" ({waiting_hint})" if waiting_hint else ""

    async def heartbeat() -> None:
        while True:
            await asyncio.sleep(interval_seconds)
            logger.info("... %s still waiting after %.0fs%s", label,
                        time.perf_counter() - started, hint)

    logger.info("--> %s started", label)
    task = asyncio.create_task(heartbeat())
    call = CallLog()
    try:
        yield call
    except BaseException as exc:
        # CancelledError included: that is how asyncio.timeout interrupts the call.
        logger.warning("<-- %s failed after %.1fs: %s", label,
                       time.perf_counter() - started, type(exc).__name__)
        raise
    else:
        suffix = f": {call.detail}" if call.detail else ""
        logger.info("<-- %s finished in %.1fs%s", label, time.perf_counter() - started, suffix)
    finally:
        task.cancel()
