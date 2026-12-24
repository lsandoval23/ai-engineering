"""Configuration: provider registry, temperature rule, env overrides and fail-fast validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from react_agent import llm
from react_agent.config import (
    MODEL_REGISTRY,
    ConfigurationError,
    get_model_spec,
    get_settings,
)
from react_agent.llm import build_chat_model
from react_agent.tools import build_tools


def test_registry_has_the_three_providers():
    assert set(MODEL_REGISTRY) == {"google_genai", "openai", "anthropic"}


def test_anthropic_gets_no_temperature(custom_config_file, monkeypatch):
    custom_config_file()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    captured: dict = {}

    def fake_init(model: str, **kwargs):
        captured.update(kwargs, model=model)
        return object()

    monkeypatch.setattr(llm, "init_chat_model", fake_init)
    build_chat_model("anthropic")

    assert captured["model_provider"] == "anthropic"
    assert captured["model"] == MODEL_REGISTRY["anthropic"].model
    assert "temperature" not in captured


def test_gemini_always_passes_model_provider_and_temperature(custom_config_file, monkeypatch):
    custom_config_file()
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    captured: dict = {}
    monkeypatch.setattr(llm, "init_chat_model", lambda model, **kwargs: captured.update(kwargs))

    build_chat_model()

    assert captured["model_provider"] == "google_genai"
    assert captured["temperature"] == 0.0


@pytest.mark.parametrize("provider", sorted(MODEL_REGISTRY))
def test_retries_and_timeout_reach_every_provider(custom_config_file, monkeypatch, provider):
    custom_config_file(llm_max_retries=3, llm_timeout_seconds=12.5)
    monkeypatch.setenv(MODEL_REGISTRY[provider].api_key_env, "test-key")
    captured: dict = {}
    monkeypatch.setattr(llm, "init_chat_model", lambda model, **kwargs: captured.update(kwargs))

    build_chat_model(provider)

    assert captured["max_retries"] == 3
    assert captured["timeout"] == 12.5


def test_zero_retries_is_rejected_because_google_reads_it_as_its_default(custom_config_file):
    custom_config_file(llm_max_retries=0)
    with pytest.raises(ValidationError):
        get_settings()


def test_unknown_provider_raises():
    with pytest.raises(ConfigurationError, match="unknown LLM provider"):
        get_model_spec("mistral")


def test_missing_key_raises(custom_config_file, monkeypatch):
    custom_config_file()
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ConfigurationError, match="OPENAI_API_KEY"):
        build_chat_model("openai")


def test_unknown_provider_in_yaml_fails_at_load(custom_config_file):
    custom_config_file(llm_provider="nope")
    with pytest.raises((ValidationError, ConfigurationError)):
        get_settings()


def test_env_overrides_the_yaml(custom_config_file, monkeypatch):
    custom_config_file()
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "gpt-4o-mini")
    monkeypatch.setenv("KB_INDEX_NAME", "other-kb")
    get_settings.cache_clear()

    settings = get_settings()

    assert settings.llm_provider == "openai"
    assert settings.llm_model == "gpt-4o-mini"
    assert settings.resolved_index_name == "other-kb-local"


def test_index_name_carries_the_embedding_provider(custom_config_file):
    custom_config_file(embedding_provider="openai")
    assert get_settings().resolved_index_name == "react-agent-kb-openai"
    assert get_settings().embedding_dimension == 1536


def test_paths_resolve_against_the_repository_root(custom_config_file):
    custom_config_file()
    settings = get_settings()
    assert settings.checkpoint_db_file.is_absolute()
    assert settings.employee_directory_file.exists()
    assert settings.docs_path.is_dir()


@pytest.mark.parametrize(("limit", "default"), [(8, 3), (2, 2)])
def test_the_search_schema_takes_its_bound_from_the_configuration(custom_config_file, limit, default):
    custom_config_file(kb_max_results=limit)
    schema = next(t for t in build_tools(None, None) if t.name == "search_knowledge_base").args_schema

    assert schema.model_validate({"query": "vacaciones"}).max_results == default
    assert schema.model_validate({"query": "vacaciones", "max_results": limit}).max_results == limit
    with pytest.raises(ValidationError):
        schema.model_validate({"query": "vacaciones", "max_results": limit + 1})


def test_recursion_limit_is_configured(custom_config_file):
    custom_config_file(recursion_limit=7)
    assert get_settings().recursion_limit == 7
