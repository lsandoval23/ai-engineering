"""One embeddings factory for ingest and retrieval, plus the model input-window check."""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any, Sequence

from langchain_core.embeddings import Embeddings

from react_agent.config import EmbeddingModelSpec, get_embedding_spec, get_settings, require_openai_key

logger = logging.getLogger(__name__)

# Fallback ratio when the model tokenizer cannot be loaded: Spanish words to model
# tokens for a sentencepiece vocabulary. Only used to keep the warning approximate
# rather than absent.
APPROX_TOKENS_PER_WORD: float = 1.45


def _spec(provider: str | None) -> EmbeddingModelSpec:
    return get_embedding_spec(provider) if provider else get_settings().embedding


@lru_cache(maxsize=2)
def build_embeddings(provider: str | None = None) -> Embeddings:
    """The ONE embedding model, used both to index and to query.

    Cached so ingest and retrieval share the same object within a process. The model
    name comes from the provider registry in ``config.py``; nothing else names a model.

    The heavy imports live inside this function on purpose: the offline test suite
    never reaches it, so ``pytest`` does not pay torch's import cost.
    """
    spec = _spec(provider)

    if spec.provider == "openai":
        from langchain_openai import OpenAIEmbeddings

        return OpenAIEmbeddings(model=spec.model_name, api_key=require_openai_key())

    from langchain_huggingface import HuggingFaceEmbeddings

    # e5 was trained with a "passage: " prefix on documents and a "query: " prefix on
    # queries, so each side gets its own encode kwargs. Applying neither, or the same
    # one to both, degrades retrieval without any error.
    embedding_kwargs: dict[str, Any] = {
        "model_name": spec.model_name,
        "encode_kwargs": {"prompt": spec.document_prefix, "normalize_embeddings": True},
        "query_encode_kwargs": {"prompt": spec.query_prefix, "normalize_embeddings": True},
    }
    # Load from the local Hugging Face cache first: after the initial download, runs
    # make no Hub requests. Only a cache miss goes to the network.
    try:
        return HuggingFaceEmbeddings(model_kwargs={"local_files_only": True}, **embedding_kwargs)
    except OSError:
        logger.info("Embedding model %s not cached; downloading it", spec.model_name)
        return HuggingFaceEmbeddings(**embedding_kwargs)


@lru_cache(maxsize=2)
def _model_tokenizer(model_name: str) -> Any | None:
    """The embedding model's own tokenizer, or None when it cannot be loaded.

    Cache-first, like ``build_embeddings``: once the model has been downloaded the
    token count needs no Hub request.
    """
    try:
        from transformers import AutoTokenizer

        try:
            return AutoTokenizer.from_pretrained(model_name, local_files_only=True)
        except OSError:
            return AutoTokenizer.from_pretrained(model_name)
    except Exception as exc:  # noqa: BLE001 - any failure here degrades to the estimate
        logger.warning("Could not load the tokenizer of %s (%s); token counts are estimated",
                       model_name, type(exc).__name__)
        return None


def count_model_tokens(text: str, provider: str | None = None) -> int:
    """Length of ``text`` in the EMBEDDING MODEL's tokens, not in cl100k tokens.

    The two units differ. Chunking is measured in cl100k tokens because that unit is
    comparable across providers, but the model's input window is expressed in the
    model's own tokens, so the truncation check has to use this function.
    """
    spec = _spec(provider)
    tokenizer = _model_tokenizer(spec.model_name)
    if tokenizer is None:
        return int(len(text.split()) * APPROX_TOKENS_PER_WORD)
    return len(tokenizer.encode(spec.document_prefix + text))


def count_oversized_chunks(texts: Sequence[str], provider: str | None = None) -> int:
    """How many texts exceed the model's input window, i.e. get silently truncated.

    Returns 0 when the provider has no practical window. This is the Module 4 course notebook's
    hidden defect made visible: it embedded 600-token chunks with a model that stops
    at 256 word pieces, so the end of every chunk never reached the vector.
    """
    spec = _spec(provider)
    if spec.max_input_tokens is None:
        return 0
    return sum(1 for text in texts if count_model_tokens(text, provider) > spec.max_input_tokens)
