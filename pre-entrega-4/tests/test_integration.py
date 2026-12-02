"""End-to-end against the real Pinecone index. Skipped without PINECONE_API_KEY."""

from __future__ import annotations

import os
import time

import pytest

from cloud_rag.config import get_settings, load_environment

load_environment()

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not os.getenv("PINECONE_API_KEY"),
        reason="needs PINECONE_API_KEY in .env and network access",
    ),
]

# describe_index_stats is not updated synchronously after an upsert, so counts are
# polled to a deadline rather than asserted immediately.
SETTLE_TIMEOUT_S: float = 60.0
SETTLE_POLL_S: float = 2.0


def _namespace_count(index) -> int:
    stats = index.describe_index_stats()
    return stats.get("namespaces", {}).get(get_settings().namespace, {}).get("vector_count", 0)


def _settled_count(index, expected: int) -> int:
    """Poll until the reported count reaches ``expected`` or the deadline passes."""
    deadline = time.monotonic() + SETTLE_TIMEOUT_S
    count = _namespace_count(index)
    while count != expected and time.monotonic() < deadline:
        time.sleep(SETTLE_POLL_S)
        count = _namespace_count(index)
    return count


@pytest.fixture(scope="module")
def index():
    from cloud_rag.index_setup import ensure_index

    return ensure_index()


def test_index_dimension_matches_the_selected_provider(index):
    stats = index.describe_index_stats()
    assert stats["dimension"] == get_settings().embedding_dimension


def test_ingesting_twice_does_not_change_the_vector_count(index):
    """Deterministic ids make the upsert idempotent.

    The course notebook re-uploads uuid4 ids on every run: its own output shows a
    4-chunk corpus growing from 12 to 16 vectors.
    """
    from cloud_rag.ingest import ingest

    first = ingest(index=index)
    after_first = _settled_count(index, first)

    second = ingest(index=index)
    after_second = _settled_count(index, after_first)

    assert first == second
    assert after_first == after_second, (
        f"vector count changed from {after_first} to {after_second}; ids are not deterministic"
    )


def test_hybrid_retrieval_finds_an_exact_term(index):
    from cloud_rag.retriever import RAGSystem

    results = RAGSystem().get_top_k("¿Qué significa el código ERR-4012?")

    assert len(results) == get_settings().top_k
    assert len({r.chunk_id for r in results}) == len(results)
    assert "catalogo_codigos_error.md" in {r.source for r in results}


def test_hybrid_retrieval_finds_a_paraphrase(index):
    from cloud_rag.retriever import RAGSystem

    results = RAGSystem().get_top_k("¿Cuánto descanso anual me corresponde tras seis años?")
    assert "politica_vacaciones.md" in {r.source for r in results}


def test_evaluation_runs_over_the_whole_golden_set(index):
    from cloud_rag.evaluate import evaluate, load_golden_set
    from cloud_rag.retriever import RAGSystem

    golden_set = load_golden_set()
    report = evaluate(RAGSystem(), golden_set)

    assert len(report.results) == len(golden_set)
    assert 0.0 <= report.mean_recall_at_k <= 1.0
    assert 0.0 <= report.mean_precision_at_k <= 1.0


def test_metadata_filter_restricts_results_to_one_category(index):
    from cloud_rag.retriever import RAGSystem

    rag = RAGSystem.vector_only(metadata_filter={"category": {"$eq": "rrhh"}})
    results = rag.get_top_k("¿Cuántos días de vacaciones me corresponden?")

    assert results
    assert {r.category for r in results} == {"rrhh"}
