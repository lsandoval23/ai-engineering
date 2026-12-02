"""Spanish-aware BM25 plus Pinecone vector retrieval, fused by EnsembleRetriever (weighted RRF)."""

from __future__ import annotations

import logging
import re
import unicodedata
from typing import Any, Sequence

from langchain_classic.retrievers import EnsembleRetriever
from langchain_community.retrievers import BM25Retriever
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever

from cloud_rag.config import get_settings
from cloud_rag.ingest import load_chunks
from cloud_rag.schemas import CHUNK_ID_KEY, RetrievedChunk

logger = logging.getLogger(__name__)

WORD_PATTERN: re.Pattern[str] = re.compile(r"\w+", re.UNICODE)

VARIANT_HYBRID: str = "hybrid"
VARIANT_BM25: str = "bm25"
VARIANT_VECTOR: str = "vector"


def tokenize_es(text: str) -> list[str]:
    """Lower-case, strip accents and split into word tokens.

    BM25Retriever's default preprocessing is ``text.split()``: no lower-casing, no
    punctuation stripping, no accent folding. For Spanish that means "Vacaciones" does
    not match "vacaciones", "contrasenas?" does not match "contrasenas", and "politica"
    does not match "politica" written with an accent.

    The same function is applied to documents and to queries, so acronyms surviving as
    lower case ("2FA" -> "2fa") still match.
    """
    lowered = text.lower()
    decomposed = unicodedata.normalize("NFKD", lowered)
    folded = "".join(char for char in decomposed if not unicodedata.combining(char))
    return WORD_PATTERN.findall(folded)


def build_bm25_retriever(chunks: Sequence[Document], k: int | None = None) -> BM25Retriever:
    """Lexical retriever over the same chunks the vector store holds."""
    settings = get_settings()
    retriever = BM25Retriever.from_documents(list(chunks), preprocess_func=tokenize_es)
    retriever.k = k if k is not None else settings.candidates_per_retriever
    return retriever


def build_vector_retriever(
    k: int | None = None,
    metadata_filter: dict | None = None,
    index: Any | None = None,
) -> BaseRetriever:
    """Semantic retriever over the Pinecone index, always scoped to the namespace."""
    from langchain_pinecone import PineconeVectorStore

    from cloud_rag.embeddings import build_embeddings
    from cloud_rag.index_setup import ensure_index

    settings = get_settings()
    store = PineconeVectorStore(
        index=index if index is not None else ensure_index(),
        embedding=build_embeddings(),
        namespace=settings.namespace,
    )
    search_kwargs: dict[str, Any] = {
        "k": k if k is not None else settings.candidates_per_retriever,
        "namespace": settings.namespace,
    }
    if metadata_filter:
        search_kwargs["filter"] = metadata_filter
    return store.as_retriever(search_kwargs=search_kwargs)


class RAGSystem:
    """Encapsulates the EnsembleRetriever and returns the top-k chunks for a query.

    The fusion is LangChain's weighted Reciprocal Rank Fusion: each document scores
    ``sum(weight / (60 + rank))`` over the retrievers that returned it. Raw BM25 and
    cosine scores are NEVER added: they do not share a scale, so whichever happens to
    be numerically larger would dominate.
    """

    def __init__(
        self,
        top_k: int | None = None,
        weights: tuple[float, float] | None = None,
        metadata_filter: dict | None = None,
        *,
        chunks: Sequence[Document] | None = None,
        bm25_retriever: BaseRetriever | None = None,
        vector_retriever: BaseRetriever | None = None,
        variant: str = VARIANT_HYBRID,
    ) -> None:
        settings = get_settings()
        self.top_k = top_k if top_k is not None else settings.top_k
        self.weights = weights or (settings.bm25_weight, settings.vector_weight)
        self._variant = variant

        # Both retrievers are built from the SAME chunk objects, so the ensemble sees
        # one document where the two retrievers agree instead of two near-duplicates.
        if variant in (VARIANT_HYBRID, VARIANT_BM25) and bm25_retriever is None:
            bm25_retriever = build_bm25_retriever(chunks if chunks is not None else load_chunks())
        if variant in (VARIANT_HYBRID, VARIANT_VECTOR) and vector_retriever is None:
            vector_retriever = build_vector_retriever(metadata_filter=metadata_filter)

        if variant == VARIANT_BM25:
            self.retriever: BaseRetriever = bm25_retriever  # type: ignore[assignment]
        elif variant == VARIANT_VECTOR:
            self.retriever = vector_retriever  # type: ignore[assignment]
        else:
            self.retriever = EnsembleRetriever(
                retrievers=[bm25_retriever, vector_retriever],
                weights=list(self.weights),
                # Fuse on the stable chunk id rather than on page_content, so two
                # retrievers returning the same chunk collapse into one fused score.
                id_key=CHUNK_ID_KEY,
            )

    @classmethod
    def bm25_only(cls, **kwargs: Any) -> "RAGSystem":
        """Lexical-only baseline for the evaluation comparison."""
        return cls(variant=VARIANT_BM25, **kwargs)

    @classmethod
    def vector_only(cls, **kwargs: Any) -> "RAGSystem":
        """Semantic-only baseline for the evaluation comparison."""
        return cls(variant=VARIANT_VECTOR, **kwargs)

    @property
    def variant(self) -> str:
        """Which configuration this instance is: hybrid, bm25 or vector."""
        return self._variant

    def get_top_k(self, query: str) -> list[RetrievedChunk]:
        """Retrieve, de-duplicate by chunk id and return exactly the top-k chunks.

        The fused list can be longer than either retriever's k, so it is sliced here.
        """
        documents = self.retriever.invoke(query)

        seen: set[str] = set()
        results: list[RetrievedChunk] = []
        for document in documents:
            metadata = document.metadata
            chunk_id = metadata.get(CHUNK_ID_KEY, "")
            if chunk_id in seen:
                continue
            seen.add(chunk_id)
            results.append(
                RetrievedChunk(
                    chunk_id=chunk_id,
                    source=metadata.get("source", "unknown"),
                    category=metadata.get("category", "unknown"),
                    section=metadata.get("section", ""),
                    text=metadata.get("text", document.page_content),
                    rank=len(results) + 1,
                )
            )
            if len(results) == self.top_k:
                break
        return results
