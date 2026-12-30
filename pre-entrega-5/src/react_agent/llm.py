"""Chat-model factory: one init_chat_model call, provider and model taken from the configuration."""

from __future__ import annotations

import logging
from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from react_agent.config import get_model_spec, get_settings, require_api_key

logger = logging.getLogger(__name__)


def build_chat_model(provider: str | None = None) -> BaseChatModel:
    """Build the configured chat model.

    ``model_provider`` is always passed: a bare "gemini-*" name would otherwise be
    inferred as Vertex AI, which needs Google Cloud credentials instead of an AI Studio
    key. Temperature is sent only to providers that accept it.

    Raises ``ConfigurationError`` for an unknown provider or an empty key variable.
    """
    settings = get_settings()
    selected = provider or settings.llm_provider
    spec = get_model_spec(selected)
    require_api_key(spec.api_key_env)

    # The LLM_MODEL override applies to the configured provider only.
    model = settings.llm_model if selected == settings.llm_provider else spec.model
    kwargs: dict[str, Any] = {
        "max_retries": settings.llm_max_retries,
        "timeout": settings.llm_timeout_seconds,
    }
    if spec.accepts_temperature:
        kwargs["temperature"] = settings.temperature

    logger.info("Chat model: %s via %s (max_retries=%d, timeout=%.0fs per attempt)",
                model, selected, settings.llm_max_retries, settings.llm_timeout_seconds)
    return init_chat_model(model, model_provider=selected, **kwargs)
