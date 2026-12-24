"""Settings: config.yaml (tunables) validated into AppSettings, plus .env (secrets and overrides)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, model_validator

PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]
CONFIG_ENV_VAR: str = "REACT_AGENT_CONFIG"
DEFAULT_CONFIG_PATH: Path = PROJECT_ROOT / "config.yaml"

PINECONE_KEY_ENV_VAR: str = "PINECONE_API_KEY"
OPENAI_KEY_ENV_VAR: str = "OPENAI_API_KEY"
LLM_MODEL_ENV_VAR: str = "LLM_MODEL"

# config.yaml keys that the environment may override. Everything else is YAML only;
# secrets are .env only.
ENV_OVERRIDES: tuple[tuple[str, str], ...] = (
    ("LLM_PROVIDER", "llm_provider"),
    ("KB_BACKEND", "kb_backend"),
    ("KB_INDEX_NAME", "index_name"),
    ("KB_NAMESPACE", "namespace"),
    ("EMBEDDING_PROVIDER", "embedding_provider"),
)

SUPPORTED_METRICS: frozenset[str] = frozenset({"cosine", "dotproduct", "euclidean"})
KB_BACKENDS: frozenset[str] = frozenset({"hybrid", "fake"})


class ConfigurationError(ValueError):
    """The configuration cannot produce a working component (unknown provider, missing key)."""


@dataclass(frozen=True)
class ModelSpec:
    """One chat-model provider: its default model, key variable and sampling support."""

    model: str
    api_key_env: str
    accepts_temperature: bool


MODEL_REGISTRY: dict[str, ModelSpec] = {
    # Default. AI Studio key; the provider must be passed explicitly, because a bare
    # "gemini-*" name is inferred as Vertex AI.
    # flash-lite rather than flash: on the free tier gemini-flash-latest allowed only 5
    # requests per minute and 20 per day (seen 2026-12-23), and one demo needs about 11.
    "google_genai": ModelSpec(model="gemini-flash-lite-latest", api_key_env="GOOGLE_API_KEY",
                              accepts_temperature=True),
    "openai": ModelSpec(model="gpt-4o", api_key_env="OPENAI_API_KEY", accepts_temperature=True),
    # Current Anthropic models reject sampling parameters, so no temperature is sent.
    "anthropic": ModelSpec(model="claude-opus-5-5", api_key_env="ANTHROPIC_API_KEY",
                           accepts_temperature=False),
}


def get_model_spec(provider: str) -> ModelSpec:
    """Look up a chat provider in the registry, or fail with the list of valid names."""
    try:
        return MODEL_REGISTRY[provider]
    except KeyError:
        known = ", ".join(sorted(MODEL_REGISTRY))
        raise ConfigurationError(
            f"unknown LLM provider {provider!r}; known providers: {known}"
        ) from None


class EmbeddingModelSpec(BaseModel):
    """One embedding provider: its model, vector dimension and input window.

    The single place an embedding model name or a dimension is written. The Pinecone
    index dimension is derived from it, so a 1536-d vector never reaches a 384-d index.
    """

    model_config = ConfigDict(frozen=True)

    provider: str
    model_name: str
    dimension: int = Field(gt=0)
    # Input window in the MODEL's own token unit; None means far larger than any chunk.
    max_input_tokens: int | None = None
    requires_api_key: bool = False
    # e5 models were trained with these prefixes; they are applied at encode time only.
    document_prefix: str = ""
    query_prefix: str = ""


EMBEDDING_MODELS: dict[str, EmbeddingModelSpec] = {
    # Default. Multilingual (Spanish included), keyless, 384 dims, 512-token window.
    "local": EmbeddingModelSpec(
        provider="local",
        model_name="intfloat/multilingual-e5-small",
        dimension=384,
        max_input_tokens=512,
        requires_api_key=False,
        document_prefix="passage: ",
        query_prefix="query: ",
    ),
    "openai": EmbeddingModelSpec(
        provider="openai",
        model_name="text-embedding-3-small",
        dimension=1536,
        max_input_tokens=None,
        requires_api_key=True,
    ),
}


def get_embedding_spec(provider: str) -> EmbeddingModelSpec:
    """Look up an embedding provider in the registry, or fail with the list of valid names."""
    try:
        return EMBEDDING_MODELS[provider]
    except KeyError:
        known = ", ".join(sorted(EMBEDDING_MODELS))
        raise ValueError(
            f"unknown embedding provider {provider!r}; known providers: {known}"
        ) from None


class AppSettings(BaseModel):
    """Every tunable of the agent and its knowledge base, loaded once from config.yaml."""

    model_config = ConfigDict(frozen=True)

    # Chat model
    llm_provider: str = Field(min_length=1)
    llm_model_override: str | None = None
    temperature: float = Field(ge=0.0, le=2.0)
    # At least 1: the Google SDK reads 0 as "use the default of 5 attempts".
    llm_max_retries: int = Field(ge=1, le=10)
    llm_timeout_seconds: float = Field(gt=0)

    # Agent loop
    recursion_limit: int = Field(ge=3, le=100)
    max_tool_rounds_hint: int = Field(ge=1)
    tool_timeout_seconds: float = Field(gt=0)
    max_context_tokens: int = Field(ge=500)
    wait_log_interval_seconds: float = Field(gt=0)

    # Paths
    checkpoint_db_path: str = Field(min_length=1)
    trace_dir: str = Field(min_length=1)
    employee_directory_path: str = Field(min_length=1)
    fake_kb_path: str = Field(min_length=1)
    docs_directory: str = Field(min_length=1)

    # Knowledge-base tool
    kb_backend: str = Field(min_length=1)
    kb_max_results: int = Field(ge=1, le=20)
    kb_snippet_chars: int = Field(ge=100)

    # Pinecone index
    index_name: str = Field(min_length=1)
    namespace: str = Field(min_length=1)
    cloud: str = Field(min_length=1)
    region: str = Field(min_length=1)
    metric: str = Field(min_length=1)
    index_ready_timeout_s: float = Field(gt=0)
    index_ready_poll_s: float = Field(gt=0)

    # Embeddings and chunking
    embedding_provider: str = Field(min_length=1)
    token_encoding: str = Field(min_length=1)
    chunk_size_tokens: int = Field(ge=100, le=2000)
    chunk_overlap_tokens: int = Field(ge=0)

    # Ingest and retrieval
    batch_size: int = Field(ge=1, le=1000)
    candidates_per_retriever: int = Field(ge=1)
    bm25_weight: float = Field(ge=0.0, le=1.0)
    vector_weight: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _coherent(self) -> "AppSettings":
        if self.chunk_overlap_tokens >= self.chunk_size_tokens:
            raise ValueError(
                f"chunk_overlap_tokens ({self.chunk_overlap_tokens}) must be smaller than "
                f"chunk_size_tokens ({self.chunk_size_tokens})"
            )
        if self.metric not in SUPPORTED_METRICS:
            raise ValueError(f"metric {self.metric!r} is not one of {sorted(SUPPORTED_METRICS)}")
        if self.kb_backend not in KB_BACKENDS:
            raise ValueError(f"kb_backend {self.kb_backend!r} is not one of {sorted(KB_BACKENDS)}")
        total_weight = self.bm25_weight + self.vector_weight
        if abs(total_weight - 1.0) > 1e-9:
            raise ValueError(f"bm25_weight + vector_weight must be 1.0, got {total_weight}")
        if self.candidates_per_retriever < self.kb_max_results:
            raise ValueError(
                f"candidates_per_retriever ({self.candidates_per_retriever}) must be at least "
                f"kb_max_results ({self.kb_max_results})"
            )
        # Fail here rather than at the first model or Pinecone call.
        get_model_spec(self.llm_provider)
        get_embedding_spec(self.embedding_provider)
        return self

    # --- Chat model -------------------------------------------------------------
    @property
    def model_spec(self) -> ModelSpec:
        """The selected chat provider's registry entry."""
        return get_model_spec(self.llm_provider)

    @property
    def llm_model(self) -> str:
        """The chat model name: the LLM_MODEL override, else the registry default."""
        return self.llm_model_override or self.model_spec.model

    # --- Embeddings -------------------------------------------------------------
    @property
    def embedding(self) -> EmbeddingModelSpec:
        """The selected embedding provider's spec: the only source of model and dimension."""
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
    def embedding_fingerprint(self) -> str:
        """What produced a stored vector: the model and the document prefix."""
        return f"{self.embedding_model_name}|{self.embedding.document_prefix}"

    @property
    def resolved_index_name(self) -> str:
        """Real index name: the base plus the embedding provider (never shared)."""
        return f"{self.index_name}-{self.embedding_provider}"

    # --- Paths ------------------------------------------------------------------
    @property
    def checkpoint_db_file(self) -> Path:
        """Absolute path of the SQLite checkpoint database."""
        return resolve_path(self.checkpoint_db_path)

    @property
    def trace_path(self) -> Path:
        """Absolute path of the traces folder."""
        return resolve_path(self.trace_dir)

    @property
    def employee_directory_file(self) -> Path:
        """Absolute path of the simulated HR directory."""
        return resolve_path(self.employee_directory_path)

    @property
    def fake_kb_file(self) -> Path:
        """Absolute path of the offline knowledge-base snippets."""
        return resolve_path(self.fake_kb_path)

    @property
    def docs_path(self) -> Path:
        """Absolute path of the policy documents folder."""
        return resolve_path(self.docs_directory)


def resolve_path(location: str) -> Path:
    """Resolve a configured path against the repository root, not the working directory."""
    path = Path(location)
    return path if path.is_absolute() else PROJECT_ROOT / path


def load_environment() -> None:
    """Load .env from the project root into the process environment."""
    load_dotenv(PROJECT_ROOT / ".env")


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    """Load and validate config.yaml, applying the .env overrides (cached).

    Set ``REACT_AGENT_CONFIG`` to point at an alternative file (the tests do).
    """
    load_environment()
    path = Path(os.getenv(CONFIG_ENV_VAR, str(DEFAULT_CONFIG_PATH)))
    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)

    for env_var, key in ENV_OVERRIDES:
        override = os.getenv(env_var)
        if override:
            raw[key] = override
    model_override = os.getenv(LLM_MODEL_ENV_VAR)
    if model_override:
        raw["llm_model_override"] = model_override

    return AppSettings.model_validate(raw)


def require_api_key(env_var: str, hint: str = "") -> str:
    """Return the value of a key variable, or fail with a message naming .env."""
    load_environment()
    key = os.getenv(env_var)
    if not key:
        suffix = f"; {hint}" if hint else ""
        raise ConfigurationError(f"{env_var} is not set; add it to .env (see .env.example){suffix}")
    return key


def require_pinecone_key() -> str:
    """Return the Pinecone key, or fail with a clear message."""
    return require_api_key(PINECONE_KEY_ENV_VAR, "or use KB_BACKEND=fake for offline runs")


def require_openai_key() -> str:
    """Return the OpenAI key, or fail with a clear message."""
    return require_api_key(OPENAI_KEY_ENV_VAR)
