"""Pydantic contracts: the single metadata interface, retrieval results and evaluation records."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Metadata keys that other layers depend on by name.
SOURCE_KEY: str = "source"
# PineconeVectorStore's default text_key. The chunk text is stored here and nowhere
# else, so a query returns vector + text + source without a second database.
TEXT_KEY: str = "text"
CHUNK_ID_KEY: str = "chunk_id"
# Scratch field added by the splitter (add_start_index) to locate the nearest heading.
# Stripped before ChunkMetadata, which forbids extra fields.
START_INDEX_KEY: str = "start_index"

GoldenType = Literal["exact_term", "paraphrase", "distractor"]
GOLDEN_TYPES: tuple[str, ...] = ("exact_term", "paraphrase", "distractor")


def build_chunk_id(source: str, chunk_index: int) -> str:
    """Deterministic vector id: the same file and position always map to the same record.

    This is what makes ingest idempotent. Random ids (the course notebook's uuid4)
    re-upload the whole corpus on every run.
    """
    return f"{source}::{chunk_index}"


class ChunkMetadata(BaseModel):
    """The one metadata interface every ingest path must go through (anti schema drift).

    ``extra="forbid"`` is the point of the class: a field renamed in one pipeline and
    not in another fails here instead of failing a metadata filter silently later.
    """

    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1)
    title: str
    category: str = Field(min_length=1)
    section: str
    chunk_index: int = Field(ge=0)
    chunk_id: str = Field(min_length=1)
    char_count: int = Field(ge=0)
    content_hash: str = Field(min_length=1)
    # The model and document prefix that produced this vector (settings.embedding_fingerprint).
    embedding_model: str = Field(min_length=1)
    ingested_at: str = Field(min_length=1)
    # The full chunk text, as BM25 sees it: never prefixed, never truncated.
    text: str = Field(min_length=1)


class RetrievedChunk(BaseModel):
    """One result of a retrieval, the public return type of RAGSystem.get_top_k."""

    model_config = ConfigDict(frozen=True)

    chunk_id: str
    source: str
    category: str
    section: str
    text: str
    rank: int = Field(ge=1)


class GoldenCase(BaseModel):
    """One benchmark question with the document that is known to answer it.

    The JSON keys are English by repo convention; the course brief's Spanish keys are
    ``pregunta`` and ``documento_id_esperado`` (the mapping is in the README).
    """

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1)
    expected_document_id: str = Field(min_length=1)
    type: GoldenType | None = None


class QuestionResult(BaseModel):
    """What the retriever returned for one golden case, and the two metrics."""

    question: str
    expected_document_id: str
    retrieved_sources: list[str]
    recall_at_k: float
    precision_at_k: float
    # Carried through from the golden case so the report can break results down by type.
    type: str | None = None

    @property
    def hit(self) -> bool:
        """Whether the expected document appeared in the top k."""
        return self.recall_at_k > 0.0


class EvaluationReport(BaseModel):
    """The evaluation of one retriever variant over the whole golden set."""

    # "hybrid", "bm25" or "vector": labels the rows of the baseline comparison table.
    variant: str
    k: int = Field(ge=1)
    results: list[QuestionResult]
    mean_recall_at_k: float
    mean_precision_at_k: float
