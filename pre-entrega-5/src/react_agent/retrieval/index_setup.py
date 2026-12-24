"""Create or validate the Pinecone Serverless index; refuse a dimension or metric mismatch."""

from __future__ import annotations

import logging
import time
from typing import Any

from react_agent.config import get_settings, require_pinecone_key

logger = logging.getLogger(__name__)


class IndexConfigurationError(RuntimeError):
    """An existing index does not match the configured embedding model.

    Raised instead of letting the run continue into a mid-batch upsert failure, which
    is the first common error of Module 4 surfacing at the worst possible moment.
    """


class KnowledgeBaseNotReadyError(RuntimeError):
    """The index does not exist or its namespace is empty: the setup steps were skipped."""


def build_client(api_key: str | None = None) -> Any:
    """The Pinecone client, with the key from .env unless one is passed explicitly."""
    from pinecone import Pinecone

    return Pinecone(api_key=api_key or require_pinecone_key())


def list_index_names(pc: Any) -> list[str]:
    """Names of the existing indexes, tolerating both shapes of the SDK's return value.

    The official Module 4 solution calls ``.names()``; the Module 4 hint notebook iterates dicts.
    Both have shipped, so neither is assumed.
    """
    listing = pc.list_indexes()
    names = getattr(listing, "names", None)
    if callable(names):
        return list(names())
    return [item["name"] if isinstance(item, dict) else item.name for item in listing]


def wait_until_ready(
    pc: Any,
    name: str,
    timeout_s: float | None = None,
    poll_s: float | None = None,
) -> None:
    """Poll the index status until it is ready, or raise TimeoutError.

    A serverless index is not queryable the instant create_index returns. The Module 4
    hint notebook skips this and can upsert into an index that is still initialising.
    """
    settings = get_settings()
    deadline = time.monotonic() + (timeout_s if timeout_s is not None else settings.index_ready_timeout_s)
    interval = poll_s if poll_s is not None else settings.index_ready_poll_s

    while True:
        status = pc.describe_index(name).status
        ready = status["ready"] if isinstance(status, dict) else status.ready
        if ready:
            logger.info("Index %r is ready", name)
            return
        if time.monotonic() >= deadline:
            raise TimeoutError(f"index {name!r} was not ready within the configured timeout")
        logger.info("Index %r is not ready yet; polling again in %.1fs", name, interval)
        time.sleep(interval)


def verify_index_configuration(pc: Any, name: str) -> None:
    """Compare an existing index's dimension and metric with the selected provider.

    Fails fast with both values in the message, rather than letting a 1536-d vector
    reach a 384-d index.
    """
    settings = get_settings()
    description = pc.describe_index(name)
    dimension = description["dimension"] if isinstance(description, dict) else description.dimension
    metric = description["metric"] if isinstance(description, dict) else description.metric

    if int(dimension) != settings.embedding_dimension:
        raise IndexConfigurationError(
            f"index {name!r} has dimension {dimension}, but provider "
            f"{settings.embedding_provider!r} ({settings.embedding_model_name}) produces "
            f"{settings.embedding_dimension}-d vectors. Use a different index name or "
            f"delete the existing index."
        )
    if str(metric) != settings.metric:
        raise IndexConfigurationError(
            f"index {name!r} uses metric {metric!r}, but the configuration requires "
            f"{settings.metric!r}. The metric cannot be changed after creation."
        )
    logger.info("Index %r matches the configuration (dimension=%s, metric=%s)",
                name, dimension, metric)


def ensure_index(pc: Any | None = None) -> Any:
    """Create the serverless index if missing, validate it if present, and return it.

    The client is injectable so the whole module is testable with no network.
    """
    from pinecone import ServerlessSpec

    settings = get_settings()
    client = pc if pc is not None else build_client()
    name = settings.resolved_index_name

    if name in list_index_names(client):
        logger.info("Index %r already exists; not re-creating it", name)
        verify_index_configuration(client, name)
        # It may still be initialising after an interrupted first run.
        wait_until_ready(client, name)
    else:
        logger.info(
            "Creating serverless index %r (dimension=%d, metric=%s, %s/%s)",
            name, settings.embedding_dimension, settings.metric, settings.cloud, settings.region,
        )
        client.create_index(
            name=name,
            dimension=settings.embedding_dimension,
            metric=settings.metric,
            spec=ServerlessSpec(cloud=settings.cloud, region=settings.region),
        )
        wait_until_ready(client, name)

    return client.Index(name)


def namespace_vector_count(index: Any, namespace: str) -> int:
    """Vectors stored in a namespace; 0 when it does not exist (eventually consistent)."""
    stats = index.describe_index_stats()
    namespaces = stats["namespaces"] if isinstance(stats, dict) else stats.namespaces
    entry = namespaces.get(namespace)
    if entry is None:
        return 0
    return entry["vector_count"] if isinstance(entry, dict) else entry.vector_count


def open_populated_index(pc: Any | None = None) -> Any:
    """Return the index for querying, or fail when index_setup or ingest was skipped.

    Unlike ``ensure_index`` it never creates anything: an empty index would silently
    leave the hybrid retriever running on keyword search alone.
    """
    settings = get_settings()
    client = pc if pc is not None else build_client()
    name = settings.resolved_index_name
    steps = ("run 'python -m react_agent.retrieval.index_setup' and "
             "'python -m react_agent.retrieval.ingest' first")

    if name not in list_index_names(client):
        raise KnowledgeBaseNotReadyError(f"Pinecone index {name!r} does not exist; {steps}")
    verify_index_configuration(client, name)
    wait_until_ready(client, name)
    index = client.Index(name)
    count = namespace_vector_count(index, settings.namespace)
    if count == 0:
        raise KnowledgeBaseNotReadyError(
            f"namespace {settings.namespace!r} of index {name!r} is empty; {steps}")
    logger.info("Namespace %r holds %d vectors", settings.namespace, count)
    return index


def main() -> None:
    """Entry point: ``python -m react_agent.retrieval.index_setup``."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    index = ensure_index()
    print(
        f"Index '{settings.resolved_index_name}' "
        f"(provider={settings.embedding_provider}, model={settings.embedding_model_name}, "
        f"dimension={settings.embedding_dimension}, metric={settings.metric}, "
        f"{settings.cloud}/{settings.region})"
    )
    print(index.describe_index_stats())


if __name__ == "__main__":
    main()
