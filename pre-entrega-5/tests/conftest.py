"""Offline test doubles and fixtures. Every test but test_integration runs without keys or network."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Callable, Iterator, Sequence

import pytest
import yaml
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.retrievers import BaseRetriever
from langchain_core.tools import BaseTool
from pinecone.exceptions import NotFoundException

from react_agent import config
from react_agent.config import CONFIG_ENV_VAR, ENV_OVERRIDES, LLM_MODEL_ENV_VAR, get_settings
from react_agent.directory import EmployeeDirectory
from react_agent.knowledge_base import FakeKnowledgeBase
from react_agent.tools import build_tools

# Fixed clock for seniority, so the tests do not change result every year.
TODAY: date = date(2026, 12, 23)

BASE_CONFIG: dict[str, Any] = {
    "llm_provider": "google_genai",
    "temperature": 0.0,
    "llm_max_retries": 2,
    "llm_timeout_seconds": 30.0,
    "recursion_limit": 10,
    "max_tool_rounds_hint": 4,
    "tool_timeout_seconds": 20.0,
    "max_context_tokens": 16000,
    "wait_log_interval_seconds": 5.0,
    "checkpoint_db_path": "checkpoints/agent.sqlite",
    "trace_dir": "traces",
    "employee_directory_path": "data/employees.json",
    "fake_kb_path": "data/fake_knowledge_base.json",
    "docs_directory": "data/docs",
    "kb_backend": "fake",
    "kb_max_results": 5,
    "kb_snippet_chars": 2500,
    "index_name": "react-agent-kb",
    "namespace": "policies",
    "cloud": "aws",
    "region": "us-east-1",
    "metric": "cosine",
    "index_ready_timeout_s": 120.0,
    "index_ready_poll_s": 1.0,
    "embedding_provider": "local",
    "token_encoding": "cl100k_base",
    "chunk_size_tokens": 600,
    "chunk_overlap_tokens": 100,
    "batch_size": 100,
    "candidates_per_retriever": 10,
    "bm25_weight": 0.5,
    "vector_weight": 0.5,
}


# --- Chat model double --------------------------------------------------------------
class ScriptedChatModel(GenericFakeChatModel):
    """Returns scripted AIMessages in order, including ones with tool_calls.

    GenericFakeChatModel does not implement bind_tools (the base class raises), so this
    subclass returns itself: the script already decides which tools are "called".
    It also records the messages each call received, so tests can inspect the prompt.
    """

    received: list[list[BaseMessage]] = []

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "ScriptedChatModel":
        return self

    async def ainvoke(self, input: Any, config: Any = None, **kwargs: Any) -> BaseMessage:
        self.received.append(list(input))
        return await super().ainvoke(input, config, **kwargs)


def tool_call(name: str, args: dict[str, Any], call_id: str) -> AIMessage:
    """An AIMessage asking for one tool call, with a short reasoning sentence."""
    return AIMessage(content=f"Llamo a {name}.", tool_calls=[{"name": name, "args": args, "id": call_id}])


def scripted_model(messages: Sequence[BaseMessage]) -> ScriptedChatModel:
    """A fresh scripted model over a copy of ``messages``."""
    return ScriptedChatModel(messages=iter(list(messages)), received=[])


class LoopingChatModel(ScriptedChatModel):
    """A model that never stops calling a tool, to exercise recursion_limit."""

    def __init__(self, **kwargs: Any) -> None:
        def forever() -> Iterator[AIMessage]:
            counter = 0
            while True:
                counter += 1
                yield tool_call("get_employee_record", {"full_name": "Andrés Muñoz Peña"}, f"loop-{counter}")

        super().__init__(messages=forever(), received=[], **kwargs)


# --- Retrieval doubles --------------------------------------------------------------
class StaticRetriever(BaseRetriever):
    """Returns a fixed list of documents, standing in for the Pinecone retriever."""

    documents: list[Document]

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun | None = None
    ) -> list[Document]:
        return list(self.documents)


class FakeIndexHandle:
    """What FakePinecone.Index(name) returns: ids per namespace, with recorded deletes."""

    def __init__(self, name: str, vectors: dict[str, set[str]] | None = None) -> None:
        self.name = name
        self.deleted: list[dict[str, Any]] = []
        # namespace -> vector ids
        self.vectors: dict[str, set[str]] = dict(vectors or {})

    def delete(self, **kwargs: Any) -> None:
        self.deleted.append(kwargs)
        namespace = kwargs["namespace"]
        if namespace not in self.vectors:
            raise NotFoundException(status=404, reason="Namespace not found")
        if kwargs.get("delete_all"):
            del self.vectors[namespace]
        else:
            self.vectors[namespace] -= set(kwargs["ids"])

    def list(self, namespace: str) -> Iterator[list[str]]:
        ids = sorted(self.vectors.get(namespace, set()))
        for start in range(0, len(ids), 2):
            yield ids[start : start + 2]

    def describe_index_stats(self) -> dict[str, Any]:
        return {"dimension": 384,
                "namespaces": {name: {"vector_count": len(ids)} for name, ids in self.vectors.items()}}


class FakePinecone:
    """A hand-written stand-in for the Pinecone client: no network, no mock magic."""

    def __init__(
        self,
        indexes: dict[str, dict[str, Any]] | None = None,
        ready_after: int = 0,
        names_via_method: bool = True,
        vectors: dict[str, set[str]] | None = None,
    ) -> None:
        self.vectors = vectors
        self.indexes: dict[str, dict[str, Any]] = dict(indexes or {})
        self.created: list[dict[str, Any]] = []
        self.describe_calls = 0
        self.ready_after = ready_after
        self.names_via_method = names_via_method

    def list_indexes(self) -> Any:
        names = list(self.indexes)
        if self.names_via_method:
            class _Listing(list):
                def names(self) -> list[str]:
                    return names

            return _Listing({"name": n} for n in names)
        return [{"name": n} for n in names]

    def create_index(self, name: str, dimension: int, metric: str, spec: Any) -> None:
        self.created.append({"name": name, "dimension": dimension, "metric": metric, "spec": spec})
        self.indexes[name] = {"dimension": dimension, "metric": metric}

    def describe_index(self, name: str) -> Any:
        self.describe_calls += 1
        index_config = self.indexes[name]

        class _Description:
            dimension = index_config["dimension"]
            metric = index_config["metric"]
            status = {"ready": self.describe_calls > self.ready_after}

        return _Description()

    def Index(self, name: str) -> FakeIndexHandle:  # noqa: N802 - mirrors the SDK's name
        return FakeIndexHandle(name, self.vectors)


def make_chunks(specs: Sequence[tuple[str, int, str]]) -> list[Document]:
    """Build chunk Documents shaped like split_documents' output: (source, index, text)."""
    documents: list[Document] = []
    for source, chunk_index, text in specs:
        documents.append(
            Document(
                page_content=text,
                metadata={
                    "source": source,
                    "title": source,
                    "category": "test",
                    "section": "Sección",
                    "chunk_index": chunk_index,
                    "chunk_id": f"{source}::{chunk_index}",
                    "char_count": len(text),
                    "content_hash": f"hash{chunk_index}",
                    "embedding_model": "test-model|",
                    "ingested_at": "2026-12-08T00:00:00+00:00",
                    "text": text,
                },
            )
        )
    return documents


# --- Fixtures -----------------------------------------------------------------------
@pytest.fixture(autouse=True)
def _isolate_from_dotenv(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep the offline suite hermetic when the developer has a real .env on disk.

    Integration tests are exempt: .env is exactly where they get their keys.
    """
    if request.node.get_closest_marker("integration") is None:
        monkeypatch.setattr(config, "load_environment", lambda: None)
        for env_var, _ in ENV_OVERRIDES:
            monkeypatch.delenv(env_var, raising=False)
        monkeypatch.delenv(LLM_MODEL_ENV_VAR, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def custom_config_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., None]]:
    """Point the app at a temporary config.yaml; ``custom_config_file(**overrides)``."""

    def _apply(**overrides: Any) -> None:
        settings = dict(BASE_CONFIG)
        settings.update(overrides)
        path = tmp_path / "config.yaml"
        path.write_text(yaml.safe_dump(settings, allow_unicode=True), encoding="utf-8")
        monkeypatch.setenv(CONFIG_ENV_VAR, str(path))
        get_settings.cache_clear()

    yield _apply
    get_settings.cache_clear()


@pytest.fixture
def offline_config(custom_config_file: Callable[..., None]) -> None:
    """The base test configuration: fake knowledge base, real data files."""
    custom_config_file()


@pytest.fixture
def directory(offline_config: None) -> EmployeeDirectory:
    """The real simulated HR directory."""
    return EmployeeDirectory.from_json(get_settings().employee_directory_file)


@pytest.fixture
def fake_kb(offline_config: None) -> FakeKnowledgeBase:
    """The offline knowledge base over data/fake_knowledge_base.json."""
    return FakeKnowledgeBase(get_settings().fake_kb_file)


@pytest.fixture
def tools(fake_kb: FakeKnowledgeBase, directory: EmployeeDirectory) -> list[BaseTool]:
    """The real tools over offline dependencies."""
    return build_tools(fake_kb, directory, today=lambda: TODAY)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """A throwaway checkpoint database file."""
    return tmp_path / "checkpoints" / "agent.sqlite"
