"""Knowledge-base backends behind one async Protocol: the hybrid RAGSystem and an offline fake."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import unicodedata
from pathlib import Path
from typing import Any, Protocol

from react_agent.config import get_settings
from react_agent.schemas import KnowledgeSnippet

logger = logging.getLogger(__name__)

WORD_PATTERN: re.Pattern[str] = re.compile(r"\w+")
# Words too common to signal relevance in the fake backend's overlap score.
STOPWORDS: frozenset[str] = frozenset(
    "a al como con cual cuales de del el en es la las le lo los me mi para por que se "
    "segun si su sus un una y o tiene tienen corresponde corresponden".split()
)


class KnowledgeBase(Protocol):
    """Anything that can answer a policy query with ranked snippets."""

    async def search(self, query: str, max_results: int) -> list[KnowledgeSnippet]:
        """Return at most ``max_results`` snippets, best first."""
        ...


def fold(text: str) -> str:
    """Lower-case and strip accents (NFKD), for accent-insensitive comparisons."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _keywords(text: str) -> set[str]:
    return {word for word in WORD_PATTERN.findall(fold(text)) if word not in STOPWORDS}


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


class HybridKnowledgeBase:
    """The graded backend: the repo's own hybrid RAGSystem (BM25 + Pinecone, RRF).

    The retrieval import happens here, so the fake backend and most tests never load
    Pinecone or the embedding model.
    """

    def __init__(self, rag_system: Any | None = None) -> None:
        if rag_system is None:
            from react_agent.retrieval.retriever import RAGSystem

            rag_system = RAGSystem()
        self._rag = rag_system
        self._snippet_chars = get_settings().kb_snippet_chars

    async def search(self, query: str, max_results: int) -> list[KnowledgeSnippet]:
        """Run the synchronous retriever in a worker thread and map its chunks to snippets."""
        chunks = await asyncio.to_thread(self._rag.get_top_k, query)
        return [
            KnowledgeSnippet(
                source=chunk.source,
                section=chunk.section,
                text=_truncate(chunk.text, self._snippet_chars),
                rank=position,
            )
            for position, chunk in enumerate(chunks[:max_results], start=1)
        ]


class FakeKnowledgeBase:
    """Offline backend over data/fake_knowledge_base.json, ranked by keyword overlap.

    For tests and keyless runs only; the graded demo uses the hybrid backend.
    """

    def __init__(self, path: Path) -> None:
        raw = json.loads(path.read_text(encoding="utf-8"))
        self._entries: list[dict[str, str]] = list(raw)
        self._snippet_chars = get_settings().kb_snippet_chars

    async def search(self, query: str, max_results: int) -> list[KnowledgeSnippet]:
        """Score each snippet by shared accent-folded keywords; drop zero scores."""
        query_words = _keywords(query)
        scored = [
            (len(query_words & _keywords(f"{entry['section']} {entry['text']}")), position, entry)
            for position, entry in enumerate(self._entries)
        ]
        ranked = sorted((item for item in scored if item[0] > 0), key=lambda item: (-item[0], item[1]))
        return [
            KnowledgeSnippet(
                source=entry["source"],
                section=entry["section"],
                text=_truncate(entry["text"], self._snippet_chars),
                rank=rank,
            )
            for rank, (_, _, entry) in enumerate(ranked[:max_results], start=1)
        ]


def build_knowledge_base(backend: str | None = None) -> KnowledgeBase:
    """Build the configured backend: "hybrid" (default) or "fake"."""
    settings = get_settings()
    selected = backend or settings.kb_backend
    if selected == "hybrid":
        logger.info("Knowledge base: hybrid RAGSystem on index %r, namespace %r",
                    settings.resolved_index_name, settings.namespace)
        return HybridKnowledgeBase()
    if selected == "fake":
        logger.info("Knowledge base: offline fake snippets from %s", settings.fake_kb_file)
        return FakeKnowledgeBase(settings.fake_kb_file)
    raise ValueError(f"unknown knowledge-base backend {selected!r}; use 'hybrid' or 'fake'")
