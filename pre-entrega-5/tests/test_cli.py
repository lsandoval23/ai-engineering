"""CLI: reading stdin without blocking exit, a clean Ctrl+C, and setup errors without traceback."""

from __future__ import annotations

import builtins
import subprocess
import sys

import pytest

from react_agent import cli, demo
from react_agent.retrieval.index_setup import KnowledgeBaseNotReadyError

# Runs the real main() on fakes, and sends Ctrl+C while the prompt waits for a line.
INTERRUPT_SCRIPT: str = """
import _thread, sys, threading
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from react_agent import agent, cli
from pathlib import Path

class Model(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self

original = agent.ReActAgent
cli.ReActAgent = lambda model, tools: original(model, tools, db_path=Path(sys.argv[1]))
cli.build_runtime = lambda: (Model(messages=iter([])), [])
threading.Timer(1.5, _thread.interrupt_main).start()
cli.main(["--thread", "t", "--quiet"])
"""


def test_ctrl_c_at_the_prompt_exits_at_once_without_a_traceback(tmp_path):
    process = subprocess.Popen(
        [sys.executable, "-c", INTERRUPT_SCRIPT, str(tmp_path / "a.sqlite")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        # stdin stays open: the prompt is still waiting for a line when Ctrl+C arrives.
        code = process.wait(timeout=60)
    finally:
        process.kill()
    output, errors = process.stdout.read(), process.stderr.read()
    assert code == cli.INTERRUPTED_EXIT_CODE, errors
    assert "Interrupted." in output
    assert "Traceback" not in errors


async def test_read_line_returns_the_line_and_reports_the_end_of_input(monkeypatch):
    monkeypatch.setattr(builtins, "input", lambda prompt: "hola")
    assert await cli.read_line("> ") == "hola"

    def closed(prompt):
        raise EOFError

    monkeypatch.setattr(builtins, "input", closed)
    with pytest.raises(EOFError):
        await cli.read_line("> ")


@pytest.mark.parametrize(("module", "argv"), [(cli, ["--new"]), (demo, [])])
def test_a_skipped_setup_step_is_reported_without_a_traceback(offline_config, monkeypatch, module, argv):
    def not_ready():
        raise KnowledgeBaseNotReadyError("namespace is empty; run ingest first")

    monkeypatch.setattr(module, "build_runtime", not_ready)
    monkeypatch.setattr(module, "configure_logging", lambda quiet: None)
    with pytest.raises(SystemExit, match="run ingest first"):
        module.main(argv)
