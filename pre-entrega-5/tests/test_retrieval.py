"""Hybrid retrieval without Pinecone: tokenizer, RAGSystem fusion, and the hybrid KB adapter."""

from __future__ import annotations

from react_agent.knowledge_base import HybridKnowledgeBase
from react_agent.retrieval.retriever import RAGSystem, tokenize_es
from react_agent.retrieval.schemas import RetrievedChunk
from tests.conftest import StaticRetriever, make_chunks


def test_tokenize_es_lowercases_and_strips_accents():
    assert tokenize_es("Política de VACACIONES, ¿antigüedad?") == ["politica", "de", "vacaciones", "antiguedad"]


def test_tokenize_es_keeps_codes_matchable():
    assert tokenize_es("Directiva SEC-07 y 2FA") == ["directiva", "sec", "07", "y", "2fa"]


def _chunks():
    return make_chunks([
        ("politica_vacaciones.md", 0, "Días por antigüedad: catorce jornadas los tres primeros años."),
        ("politica_vacaciones.md", 1, "Solicitud y preaviso de las vacaciones."),
        ("politica_teletrabajo.md", 0, "Modalidad híbrida: tres jornadas en remoto."),
        ("politica_teletrabajo.md", 1, "Soporte Tier-1 es presencial."),
        ("politica_seguridad_informatica.md", 0, "El segundo factor 2FA es obligatorio."),
        ("politica_acceso_remoto.md", 0, "Toda conexión pasa por VPN-CORP."),
    ])


def test_rag_system_returns_at_most_top_k_unique_chunks(offline_config):
    chunks = _chunks()
    # The fake vector side returns duplicates of what BM25 also finds.
    vector = StaticRetriever(documents=[chunks[0], chunks[2], chunks[0], chunks[5]])
    rag = RAGSystem(top_k=3, vector_retriever=vector, chunks=chunks)

    results = rag.get_top_k("vacaciones por antigüedad")

    assert len(results) <= 3
    ids = [result.chunk_id for result in results]
    assert len(ids) == len(set(ids))
    assert [result.rank for result in results] == list(range(1, len(results) + 1))
    # Found by both retrievers, so RRF puts it first.
    assert ids[0] == "politica_vacaciones.md::0"


class _StubRag:
    def get_top_k(self, query: str) -> list[RetrievedChunk]:
        return [
            RetrievedChunk(chunk_id=f"doc.md::{i}", source="doc.md", category="rrhh",
                           section="S", text="x" * 5000, rank=i + 1)
            for i in range(5)
        ]


async def test_hybrid_knowledge_base_slices_and_truncates(custom_config_file):
    custom_config_file(kb_snippet_chars=200)
    kb = HybridKnowledgeBase(rag_system=_StubRag())

    snippets = await kb.search("vacaciones", max_results=2)

    assert len(snippets) == 2
    assert all(len(snippet.text) <= 200 for snippet in snippets)
    assert [snippet.rank for snippet in snippets] == [1, 2]
