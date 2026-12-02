"""Offline test doubles and fixtures. Every test but test_integration runs without keys or network."""

from __future__ import annotations

from typing import Any, Sequence

import pytest
import yaml
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever

from cloud_rag import config
from cloud_rag.config import CONFIG_ENV_VAR, get_settings

BASE_CONFIG: dict[str, Any] = {
    "index_name": "cloud-rag-hybrid",
    "namespace": "dev",
    "cloud": "aws",
    "region": "us-east-1",
    "metric": "cosine",
    "index_ready_timeout_s": 120.0,
    "index_ready_poll_s": 1.0,
    "embedding_provider": "local",
    "docs_directory": "data/docs",
    "golden_set_path": "data/golden_set.json",
    "token_encoding": "cl100k_base",
    "chunk_size_tokens": 600,
    "chunk_overlap_tokens": 100,
    "batch_size": 100,
    "top_k": 5,
    "bm25_weight": 0.5,
    "vector_weight": 0.5,
    "candidates_per_retriever": 10,
}


class StaticRetriever(BaseRetriever):
    """Returns a fixed list of documents, standing in for the Pinecone retriever.

    A real BaseRetriever subclass rather than a mock, so the ensemble exercises the
    genuine invoke path.
    """

    documents: list[Document]

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun | None = None
    ) -> list[Document]:
        return list(self.documents)


class FakeIndexHandle:
    """What FakePinecone.Index(name) returns; records deletes."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.deleted: list[dict[str, Any]] = []

    def delete(self, **kwargs: Any) -> None:
        self.deleted.append(kwargs)

    def describe_index_stats(self) -> dict[str, Any]:
        return {"dimension": 384, "namespaces": {}, "total_vector_count": 0}


class FakePinecone:
    """A hand-written stand-in for the Pinecone client: no network, no mock magic.

    Spelling out the SDK's shape is deliberate. A MagicMock would accept any call and
    hide a signature change; this fails loudly instead.
    """

    def __init__(
        self,
        indexes: dict[str, dict[str, Any]] | None = None,
        ready_after: int = 0,
        names_via_method: bool = True,
    ) -> None:
        # name -> {"dimension": int, "metric": str}
        self.indexes: dict[str, dict[str, Any]] = dict(indexes or {})
        self.created: list[dict[str, Any]] = []
        self.describe_calls = 0
        # Number of describe_index calls that report "not ready" before flipping.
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
        config = self.indexes[name]

        class _Description:
            dimension = config["dimension"]
            metric = config["metric"]
            status = {"ready": self.describe_calls > self.ready_after}

        return _Description()

    def Index(self, name: str) -> FakeIndexHandle:  # noqa: N802 - mirrors the SDK's name
        return FakeIndexHandle(name)


def make_chunks(specs: Sequence[tuple[str, int, str]]) -> list[Document]:
    """Build chunk Documents shaped like split_documents' output: (source, index, text)."""
    documents: list[Document] = []
    for source, chunk_index, text in specs:
        chunk_id = f"{source}::{chunk_index}"
        documents.append(
            Document(
                page_content=text,
                metadata={
                    "source": source,
                    "title": source,
                    "category": "test",
                    "section": "",
                    "chunk_index": chunk_index,
                    "chunk_id": chunk_id,
                    "char_count": len(text),
                    "content_hash": f"hash{chunk_index}",
                    "embedding_model": "test-model|",
                    "ingested_at": "2026-09-20T00:00:00+00:00",
                    "text": text,
                },
            )
        )
    return documents


@pytest.fixture(autouse=True)
def _isolate_from_dotenv(request, monkeypatch):
    """Keep the offline suite hermetic when the developer has a real .env on disk.

    ``get_settings`` calls ``load_environment``, which loads .env into the process.
    Without this, a local .env silently overrides the YAML a test just wrote, and the
    suite passes or fails depending on whether the developer has set up their keys.
    Integration tests are exempt: .env is exactly where they get PINECONE_API_KEY.
    """
    if request.node.get_closest_marker("integration") is None:
        monkeypatch.setattr(config, "load_environment", lambda: None)
        for env_var in (
            config.INDEX_NAME_ENV_VAR,
            config.NAMESPACE_ENV_VAR,
            config.PROVIDER_ENV_VAR,
        ):
            monkeypatch.delenv(env_var, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def custom_config_file(tmp_path, monkeypatch):
    """Point the app at a temporary config.yaml, proving behaviour is config-driven.

    ``custom_config_file(**overrides)`` merges each override into BASE_CONFIG.
    """

    def _apply(**overrides: Any) -> None:
        settings = dict(BASE_CONFIG)
        settings.update(overrides)
        path = tmp_path / "config.yaml"
        path.write_text(yaml.safe_dump(settings, allow_unicode=True), encoding="utf-8")
        monkeypatch.setenv(CONFIG_ENV_VAR, str(path))
        get_settings.cache_clear()

    yield _apply
    get_settings.cache_clear()
