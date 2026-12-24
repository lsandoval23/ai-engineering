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

from react_agent.config import get_settings
from react_agent.retrieval.ingest import load_chunks
from react_agent.retrieval.schemas import CHUNK_ID_KEY, RetrievedChunk

logger = logging.getLogger(__name__)

WORD_PATTERN: re.Pattern[str] = re.compile(r"\w+", re.UNICODE)


def tokenize_es(text: str) -> list[str]:
    """Lower-case, strip accents and split into word tokens.

    BM25Retriever's default preprocessing is ``text.split()``: no lower-casing, no
    punctuation stripping, no accent folding, so "Vacaciones" would not match
    "vacaciones" and "política" would not match "politica". The same function is
    applied to documents and queries.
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


def build_vector_retriever(k: int | None = None, index: Any | None = None) -> BaseRetriever:
    """Semantic retriever over the Pinecone index, always scoped to the namespace."""
    from langchain_pinecone import PineconeVectorStore

    from react_agent.retrieval.embeddings import build_embeddings
    from react_agent.retrieval.index_setup import open_populated_index

    settings = get_settings()
    store = PineconeVectorStore(
        index=index if index is not None else open_populated_index(),
        embedding=build_embeddings(),
        namespace=settings.namespace,
    )
    return store.as_retriever(
        search_kwargs={
            "k": k if k is not None else settings.candidates_per_retriever,
            "namespace": settings.namespace,
        }
    )


class RAGSystem:
    """Encapsulates the EnsembleRetriever and returns the top-k chunks for a query.

    The fusion is LangChain's weighted Reciprocal Rank Fusion: each document scores
    ``sum(weight / (60 + rank))`` over the retrievers that returned it. Raw BM25 and
    cosine scores are NEVER added: they do not share a scale.
    """

    def __init__(
        self,
        top_k: int | None = None,
        weights: tuple[float, float] | None = None,
        vector_retriever: BaseRetriever | None = None,
        *,
        chunks: Sequence[Document] | None = None,
    ) -> None:
        settings = get_settings()
        self.top_k = top_k if top_k is not None else settings.kb_max_results
        self.weights = weights or (settings.bm25_weight, settings.vector_weight)

        # Both retrievers see the SAME chunk objects (one chunking path), so the
        # ensemble fuses agreeing results instead of treating them as two documents.
        bm25 = build_bm25_retriever(chunks if chunks is not None else load_chunks())
        vector = vector_retriever if vector_retriever is not None else build_vector_retriever()
        self.retriever: BaseRetriever = EnsembleRetriever(
            retrievers=[bm25, vector],
            weights=list(self.weights),
            # Fuse on the stable chunk id rather than on page_content.
            id_key=CHUNK_ID_KEY,
        )

    def get_top_k(self, query: str) -> list[RetrievedChunk]:
        """Retrieve, de-duplicate by chunk id and return at most top_k chunks, ranked from 1."""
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
        logger.info("Retrieved %d chunks for query %r", len(results), query)
        return results
