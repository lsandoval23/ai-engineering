"""Settings: config.yaml (tunables) validated into AppSettings, plus .env (secrets and overrides)."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, model_validator

PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]
CONFIG_ENV_VAR: str = "CLOUD_RAG_CONFIG"
DEFAULT_CONFIG_PATH: Path = PROJECT_ROOT / "config.yaml"

PINECONE_KEY_ENV_VAR: str = "PINECONE_API_KEY"
OPENAI_KEY_ENV_VAR: str = "OPENAI_API_KEY"

# The course brief requires INDEX_NAME in .env, so these three YAML values accept an
# environment override. Everything else is config.yaml only; secrets are .env only.
INDEX_NAME_ENV_VAR: str = "INDEX_NAME"
NAMESPACE_ENV_VAR: str = "NAMESPACE"
PROVIDER_ENV_VAR: str = "EMBEDDING_PROVIDER"

# The brief's chunking range: too small loses context, too large dilutes the embedding.
MIN_CHUNK_TOKENS: int = 500
MAX_CHUNK_TOKENS: int = 800

SUPPORTED_METRICS: frozenset[str] = frozenset({"cosine", "dotproduct", "euclidean"})


class EmbeddingModelSpec(BaseModel):
    """One embedding provider: its model, vector dimension and input window.

    This registry is the single place a model name or a dimension is written. The
    Pinecone index dimension is derived from it, which is what prevents the course's
    first common error: a 1536-d vector inserted into a 384-d index.
    """

    model_config = ConfigDict(frozen=True)

    provider: str
    model_name: str
    dimension: int = Field(gt=0)
    # Input window in the MODEL's own token unit, which is not the chunker's unit.
    # None means the window is far larger than any chunk we produce.
    max_input_tokens: int | None = None
    requires_api_key: bool = False
    # e5 models were trained with these prefixes; omitting them degrades retrieval
    # silently. They are applied at encode time only, never stored in the metadata.
    document_prefix: str = ""
    query_prefix: str = ""


EMBEDDING_MODELS: dict[str, EmbeddingModelSpec] = {
    # Default. Multilingual (Spanish included), keyless, 384 dims, 512-token window.
    # Replaces the course notebook's all-MiniLM-L6-v2, which is English-trained and
    # truncates at 256 word pieces, about a third of a 600-token chunk.
    "local": EmbeddingModelSpec(
        provider="local",
        model_name="intfloat/multilingual-e5-small",
        dimension=384,
        max_input_tokens=512,
        requires_api_key=False,
        document_prefix="passage: ",
        query_prefix="query: ",
    ),
    # The brief's own example. Multilingual, window far beyond a 600-token chunk.
    "openai": EmbeddingModelSpec(
        provider="openai",
        model_name="text-embedding-3-small",
        dimension=1536,
        max_input_tokens=None,
        requires_api_key=True,
    ),
    # To reproduce the course notebook's model, add another entry here:
    #   "local_minilm": model sentence-transformers/all-MiniLM-L6-v2, 384 dims,
    #                   max_input_tokens 256, no prefixes.
    # It gets its own index automatically, because the index name carries the provider.
}


def get_embedding_spec(provider: str) -> EmbeddingModelSpec:
    """Look up a provider in the registry, or fail with the list of valid names."""
    try:
        return EMBEDDING_MODELS[provider]
    except KeyError:
        known = ", ".join(sorted(EMBEDDING_MODELS))
        raise ValueError(
            f"unknown embedding provider {provider!r}; known providers: {known}"
        ) from None


class AppSettings(BaseModel):
    """Every tunable of the system, loaded once from config.yaml and validated."""

    model_config = ConfigDict(frozen=True)

    # Pinecone index
    index_name: str = Field(min_length=1)
    namespace: str = Field(min_length=1)
    cloud: str = Field(min_length=1)
    region: str = Field(min_length=1)
    metric: str = Field(min_length=1)
    index_ready_timeout_s: float = Field(gt=0)
    index_ready_poll_s: float = Field(gt=0)

    # Embeddings
    embedding_provider: str = Field(min_length=1)

    # Data
    docs_directory: str = Field(min_length=1)
    golden_set_path: str = Field(min_length=1)

    # Chunking
    token_encoding: str = Field(min_length=1)
    chunk_size_tokens: int = Field(ge=MIN_CHUNK_TOKENS, le=MAX_CHUNK_TOKENS)
    chunk_overlap_tokens: int = Field(ge=0)

    # Ingest
    batch_size: int = Field(ge=1, le=1000)

    # Retrieval
    top_k: int = Field(ge=1)
    bm25_weight: float = Field(ge=0.0, le=1.0)
    vector_weight: float = Field(ge=0.0, le=1.0)
    candidates_per_retriever: int = Field(ge=1)

    @model_validator(mode="after")
    def _coherent(self) -> "AppSettings":
        if self.chunk_overlap_tokens >= self.chunk_size_tokens:
            raise ValueError(
                f"chunk_overlap_tokens ({self.chunk_overlap_tokens}) must be smaller than "
                f"chunk_size_tokens ({self.chunk_size_tokens})"
            )
        if self.metric not in SUPPORTED_METRICS:
            raise ValueError(f"metric {self.metric!r} is not one of {sorted(SUPPORTED_METRICS)}")
        total_weight = self.bm25_weight + self.vector_weight
        if abs(total_weight - 1.0) > 1e-9:
            raise ValueError(
                f"bm25_weight + vector_weight must be 1.0, got {total_weight} "
                f"({self.bm25_weight} + {self.vector_weight})"
            )
        if self.candidates_per_retriever < self.top_k:
            raise ValueError(
                f"candidates_per_retriever ({self.candidates_per_retriever}) must be at least "
                f"top_k ({self.top_k}); otherwise the fusion cannot fill the top-k"
            )
        # Fails here rather than at the first Pinecone call.
        get_embedding_spec(self.embedding_provider)
        return self

    @property
    def embedding(self) -> EmbeddingModelSpec:
        """The selected provider's spec: the only source of model name and dimension."""
        return get_embedding_spec(self.embedding_provider)

    @property
    def embedding_model_name(self) -> str:
        """Name of the model that both indexes and queries."""
        return self.embedding.model_name

    @property
    def embedding_dimension(self) -> int:
        """Vector dimension the Pinecone index must be created with."""
        return self.embedding.dimension

    @property
    def resolved_index_name(self) -> str:
        """Real index name: the base plus the provider.

        Two providers never share an index. Their vectors are not comparable even when
        the dimensions match, and here they do not match at all (384 vs 1536), so a
        shared index would fail on the first upsert.
        """
        return f"{self.index_name}-{self.embedding_provider}"

    @property
    def embedding_fingerprint(self) -> str:
        """What produced a stored vector: the model and the document prefix.

        Recorded on every chunk, so a model or prefix change is detectable afterwards.
        """
        return f"{self.embedding_model_name}|{self.embedding.document_prefix}"

    @property
    def docs_path(self) -> Path:
        """Absolute path of the documents folder."""
        return _resolve(self.docs_directory)

    @property
    def golden_set_file(self) -> Path:
        """Absolute path of the golden-set JSON file."""
        return _resolve(self.golden_set_path)


def _resolve(location: str) -> Path:
    path = Path(location)
    return path if path.is_absolute() else PROJECT_ROOT / path


def load_environment() -> None:
    """Load .env from the project root into the process environment (secrets only)."""
    load_dotenv(PROJECT_ROOT / ".env")


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    """Load and validate config.yaml, applying the three .env overrides (cached).

    Set ``CLOUD_RAG_CONFIG`` to point at an alternative file (the tests do).
    """
    load_environment()
    path = Path(os.getenv(CONFIG_ENV_VAR, str(DEFAULT_CONFIG_PATH)))
    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)

    for env_var, key in (
        (INDEX_NAME_ENV_VAR, "index_name"),
        (NAMESPACE_ENV_VAR, "namespace"),
        (PROVIDER_ENV_VAR, "embedding_provider"),
    ):
        override = os.getenv(env_var)
        if override:
            raw[key] = override

    return AppSettings.model_validate(raw)


def require_pinecone_key() -> str:
    """Return the Pinecone key, or fail with a clear message naming .env."""
    load_environment()
    key = os.getenv(PINECONE_KEY_ENV_VAR)
    if not key:
        raise ValueError(f"{PINECONE_KEY_ENV_VAR} is not set; add it to .env (see .env.example)")
    return key


def require_openai_key() -> str:
    """Return the OpenAI key, or fail with a clear message naming .env."""
    load_environment()
    key = os.getenv(OPENAI_KEY_ENV_VAR)
    if not key:
        raise ValueError(
            f"{OPENAI_KEY_ENV_VAR} is not set; add it to .env (see .env.example), "
            f"or use the keyless default EMBEDDING_PROVIDER=local"
        )
    return key
