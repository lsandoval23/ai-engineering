"""Retrieval contracts: the single chunk-metadata interface and the retrieval result model."""

from __future__ import annotations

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


def build_chunk_id(source: str, chunk_index: int) -> str:
    """Deterministic vector id: the same file and position always map to the same record.

    This is what makes ingest idempotent. Random ids (the Module 4 course notebook's uuid4)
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

