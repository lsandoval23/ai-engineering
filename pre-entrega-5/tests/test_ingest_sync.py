"""Ingest keeps the namespace equal to the corpus: stale vectors go, and a first --reset works."""

from __future__ import annotations

import pytest

from react_agent.config import get_settings
from react_agent.retrieval import ingest as ingest_module
from react_agent.retrieval.ingest import delete_stale_vectors, ingest, load_chunks
from tests.conftest import FakeIndexHandle, make_chunks


@pytest.fixture
def fake_upsert(monkeypatch):
    """Replace embedding and upload by writing the ids into the fake index."""

    def _upsert(chunks, index):
        ids = {chunk.metadata["chunk_id"] for chunk in chunks}
        index.vectors.setdefault(get_settings().namespace, set()).update(ids)
        return len(chunks)

    monkeypatch.setattr(ingest_module, "upsert_chunks", _upsert)
    monkeypatch.setattr(ingest_module, "report_oversized", lambda chunks: 0)


def test_only_vectors_without_a_chunk_are_deleted(custom_config_file):
    custom_config_file(batch_size=2)
    index = FakeIndexHandle("i", {"policies": {"a.md::0", "a.md::1", "a.md::2", "old.md::0", "old.md::1"},
                                  "other": {"old.md::0"}})

    deleted = delete_stale_vectors(index, make_chunks([("a.md", 0, "x"), ("a.md", 1, "y")]), "policies")

    assert deleted == 3
    assert index.vectors == {"policies": {"a.md::0", "a.md::1"}, "other": {"old.md::0"}}
    assert [len(call["ids"]) for call in index.deleted] == [2, 1]


def test_ingest_leaves_exactly_the_current_chunks(offline_config, fake_upsert):
    index = FakeIndexHandle("i", {"policies": {"politica_borrada.md::0"}})
    total = ingest(index=index)
    assert index.vectors["policies"] == {c.metadata["chunk_id"] for c in load_chunks()}
    assert total == len(index.vectors["policies"])


def test_reset_works_when_the_namespace_does_not_exist_yet(offline_config, fake_upsert):
    index = FakeIndexHandle("i")
    assert ingest(reset=True, index=index) == len(index.vectors["policies"])
