"""Spanish tokenisation and the hybrid fusion, with an injected fake vector retriever."""

from __future__ import annotations

from cloud_rag.retriever import RAGSystem, build_bm25_retriever, tokenize_es
from tests.conftest import StaticRetriever, make_chunks

CHUNKS = make_chunks(
    [
        ("seguridad.md", 0, "Las contraseñas corporativas se renuevan cada noventa días."),
        ("seguridad.md", 1, "El segundo factor 2FA es obligatorio en todas las aplicaciones."),
        ("acceso.md", 0, "El acceso remoto se realiza a través de VPN-CORP con certificado."),
        ("acceso.md", 1, "Las sesiones hacia producción pasan por el bastión bastion-nl."),
        ("errores.md", 0, "El código ERR-4012 indica un peso declarado fuera de rango."),
        ("errores.md", 1, "El código ERR-5021 indica tiempo de espera agotado."),
        ("vacaciones.md", 0, "Corresponden veintiuna jornadas anuales entre el cuarto año."),
        ("vacaciones.md", 1, "El preaviso mínimo es de treinta días naturales."),
        ("api.md", 0, "La cabecera X-Atlas-Key autentica cada llamada a la API Atlas."),
        ("api.md", 1, "El endpoint /v2/envios crea una expedición nueva."),
        ("sla.md", 0, "Se garantiza una disponibilidad mensual del 99,9 por ciento."),
        ("sla.md", 1, "El crédito de servicio se aplica sobre la factura siguiente."),
    ]
)


def _by_id(chunk_id: str):
    return next(chunk for chunk in CHUNKS if chunk.metadata["chunk_id"] == chunk_id)


def test_tokenize_lowercases_strips_accents_and_punctuation():
    assert tokenize_es("¿Cuántas Contraseñas?") == ["cuantas", "contrasenas"]


def test_tokenize_keeps_acronyms_and_digits_together():
    assert tokenize_es("2FA") == ["2fa"]
    assert "err" in tokenize_es("ERR-4012") and "4012" in tokenize_es("ERR-4012")


def test_tokenize_makes_accented_and_unaccented_spellings_match():
    assert tokenize_es("política") == tokenize_es("politica")


def test_tokenize_is_applied_identically_to_documents_and_queries():
    assert tokenize_es("VPN-CORP") == tokenize_es("vpn-corp")


def test_bm25_finds_an_exact_term_no_vector_would_match():
    retriever = build_bm25_retriever(CHUNKS, k=3)
    sources = [doc.metadata["source"] for doc in retriever.invoke("ERR-4012")]
    assert sources[0] == "errores.md"


def test_get_top_k_returns_exactly_top_k_unique_chunks():
    rag = RAGSystem(
        top_k=5,
        chunks=CHUNKS,
        vector_retriever=StaticRetriever(documents=CHUNKS[:6]),
    )
    results = rag.get_top_k("¿Cada cuánto se renuevan las contraseñas?")

    assert len(results) == 5
    assert len({r.chunk_id for r in results}) == 5
    assert [r.rank for r in results] == [1, 2, 3, 4, 5]


def test_retrieved_chunks_carry_the_metadata_the_report_needs():
    rag = RAGSystem(chunks=CHUNKS, vector_retriever=StaticRetriever(documents=CHUNKS[:6]))
    result = rag.get_top_k("VPN-CORP")[0]

    assert result.source.endswith(".md")
    assert result.text
    assert result.category == "test"


def test_fusion_promotes_a_chunk_both_retrievers_return():
    """Weighted RRF, not a score sum: agreement across retrievers is what wins.

    The vector side is scripted to rank an unrelated chunk first and the BM25 answer
    third. Because BM25 also ranks that answer first, the fused score of the agreed
    chunk beats the one only the vector side returned.
    """
    agreed = _by_id("errores.md::0")
    vector_only_first = _by_id("sla.md::0")
    rag = RAGSystem(
        chunks=CHUNKS,
        vector_retriever=StaticRetriever(
            documents=[vector_only_first, _by_id("sla.md::1"), agreed]
        ),
    )

    results = rag.get_top_k("ERR-4012")
    order = [r.chunk_id for r in results]

    assert order.index("errores.md::0") < order.index("sla.md::0")


def test_bm25_only_variant_needs_no_vector_retriever():
    rag = RAGSystem.bm25_only(chunks=CHUNKS)
    results = rag.get_top_k("¿Qué significa ERR-4012?")

    assert rag.variant == "bm25"
    assert len(results) == 5
    assert results[0].source == "errores.md"


def test_vector_only_variant_uses_only_the_injected_retriever():
    rag = RAGSystem.vector_only(vector_retriever=StaticRetriever(documents=CHUNKS[:7]))
    results = rag.get_top_k("cualquier cosa")

    assert rag.variant == "vector"
    assert len(results) == 5
    assert [r.chunk_id for r in results] == [c.metadata["chunk_id"] for c in CHUNKS[:5]]


def test_hybrid_is_the_default_variant():
    rag = RAGSystem(chunks=CHUNKS, vector_retriever=StaticRetriever(documents=CHUNKS[:3]))
    assert rag.variant == "hybrid"


def test_duplicate_documents_from_both_retrievers_collapse_to_one_result():
    """The same chunk returned by both sides must occupy one slot, not two."""
    duplicated = CHUNKS[:5]
    rag = RAGSystem(
        top_k=5,
        chunks=duplicated,
        vector_retriever=StaticRetriever(documents=duplicated),
    )
    results = rag.get_top_k("contraseñas")

    assert len({r.chunk_id for r in results}) == len(results)


def test_fewer_available_chunks_than_top_k_returns_what_exists():
    few = CHUNKS[:3]
    rag = RAGSystem(top_k=5, chunks=few, vector_retriever=StaticRetriever(documents=few))
    assert len(rag.get_top_k("contraseñas")) == 3
