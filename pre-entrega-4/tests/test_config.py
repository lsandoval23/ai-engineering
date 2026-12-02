"""The provider registry and the config validators, with no keys and no network."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from cloud_rag.config import (
    EMBEDDING_MODELS,
    MAX_CHUNK_TOKENS,
    MIN_CHUNK_TOKENS,
    get_embedding_spec,
    get_settings,
)


def test_local_provider_is_multilingual_384_dimensions():
    spec = get_embedding_spec("local")
    assert spec.dimension == 384
    assert not spec.requires_api_key


def test_openai_provider_is_1536_dimensions():
    spec = get_embedding_spec("openai")
    assert spec.dimension == 1536
    assert spec.model_name == "text-embedding-3-small"
    assert spec.requires_api_key


def test_unknown_provider_raises_with_the_known_names():
    with pytest.raises(ValueError, match="unknown embedding provider"):
        get_embedding_spec("chromadb")


def test_local_spec_carries_the_e5_prefixes_and_its_window():
    """e5 without its prefixes degrades retrieval with no error at all."""
    spec = get_embedding_spec("local")
    assert spec.document_prefix == "passage: "
    assert spec.query_prefix == "query: "
    assert spec.max_input_tokens == 512


def test_every_registered_provider_has_a_distinct_model():
    models = [spec.model_name for spec in EMBEDDING_MODELS.values()]
    assert len(set(models)) == len(models)


def test_index_name_carries_the_provider_so_two_models_never_share_an_index(custom_config_file):
    custom_config_file(embedding_provider="local")
    local_name = get_settings().resolved_index_name
    custom_config_file(embedding_provider="openai")
    openai_name = get_settings().resolved_index_name

    assert local_name != openai_name
    assert local_name.endswith("-local")
    assert openai_name.endswith("-openai")


def test_dimension_follows_the_selected_provider(custom_config_file):
    custom_config_file(embedding_provider="local")
    assert get_settings().embedding_dimension == 384
    custom_config_file(embedding_provider="openai")
    assert get_settings().embedding_dimension == 1536


def test_fingerprint_distinguishes_the_providers(custom_config_file):
    custom_config_file(embedding_provider="local")
    local_fingerprint = get_settings().embedding_fingerprint
    custom_config_file(embedding_provider="openai")
    assert local_fingerprint != get_settings().embedding_fingerprint


def test_default_configuration_is_valid():
    settings = get_settings()
    assert settings.top_k == 5
    assert MIN_CHUNK_TOKENS <= settings.chunk_size_tokens <= MAX_CHUNK_TOKENS
    assert settings.candidates_per_retriever >= settings.top_k


def test_chunk_size_outside_the_briefs_range_is_rejected(custom_config_file):
    with pytest.raises(ValidationError):
        custom_config_file(chunk_size_tokens=900)
        get_settings()


def test_overlap_at_or_above_chunk_size_is_rejected(custom_config_file):
    with pytest.raises(ValidationError, match="chunk_overlap_tokens"):
        custom_config_file(chunk_overlap_tokens=600)
        get_settings()


def test_weights_must_sum_to_one(custom_config_file):
    with pytest.raises(ValidationError, match="must be 1.0"):
        custom_config_file(bm25_weight=0.5, vector_weight=0.9)
        get_settings()


def test_candidates_below_top_k_is_rejected(custom_config_file):
    with pytest.raises(ValidationError, match="candidates_per_retriever"):
        custom_config_file(candidates_per_retriever=3)
        get_settings()


def test_unsupported_metric_is_rejected(custom_config_file):
    with pytest.raises(ValidationError, match="metric"):
        custom_config_file(metric="manhattan")
        get_settings()


def test_unknown_provider_in_the_yaml_is_rejected(custom_config_file):
    with pytest.raises(ValidationError):
        custom_config_file(embedding_provider="cohere")
        get_settings()


def test_environment_overrides_the_yaml(custom_config_file, monkeypatch):
    """The brief requires INDEX_NAME in .env, so the environment wins over config.yaml."""
    custom_config_file(index_name="from-yaml", namespace="yaml-ns")
    monkeypatch.setenv("INDEX_NAME", "from-env")
    monkeypatch.setenv("NAMESPACE", "env-ns")
    get_settings.cache_clear()

    settings = get_settings()
    assert settings.index_name == "from-env"
    assert settings.namespace == "env-ns"
