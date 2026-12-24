"""Index creation and the dimension/metric guard, against a hand-written fake client."""

from __future__ import annotations

import pytest

from react_agent.config import get_settings
from react_agent.retrieval.index_setup import (
    IndexConfigurationError,
    KnowledgeBaseNotReadyError,
    ensure_index,
    list_index_names,
    open_populated_index,
    verify_index_configuration,
    wait_until_ready,
)
from tests.conftest import FakePinecone


def test_creates_a_serverless_index_with_the_provider_dimension(custom_config_file):
    custom_config_file(embedding_provider="local")
    settings = get_settings()
    pc = FakePinecone()

    ensure_index(pc)

    assert len(pc.created) == 1
    created = pc.created[0]
    assert created["name"] == settings.resolved_index_name
    assert created["dimension"] == 384
    assert created["metric"] == "cosine"
    assert created["spec"].cloud == "aws"
    assert created["spec"].region == "us-east-1"


def test_openai_provider_creates_a_1536_dimension_index(custom_config_file):
    custom_config_file(embedding_provider="openai")
    pc = FakePinecone()

    ensure_index(pc)

    assert pc.created[0]["dimension"] == 1536
    assert pc.created[0]["name"].endswith("-openai")


def test_an_existing_index_is_not_recreated(custom_config_file):
    custom_config_file()
    name = get_settings().resolved_index_name
    pc = FakePinecone({name: {"dimension": 384, "metric": "cosine"}})

    ensure_index(pc)

    assert pc.created == []


def test_dimension_mismatch_raises_and_names_both_values(custom_config_file):
    """Module 4's first common error, caught before the upsert instead of during it."""
    custom_config_file(embedding_provider="openai")  # expects 1536
    name = get_settings().resolved_index_name
    pc = FakePinecone({name: {"dimension": 384, "metric": "cosine"}})

    with pytest.raises(IndexConfigurationError) as excinfo:
        ensure_index(pc)

    message = str(excinfo.value)
    assert "384" in message and "1536" in message


def test_metric_mismatch_raises(custom_config_file):
    custom_config_file()
    name = get_settings().resolved_index_name
    pc = FakePinecone({name: {"dimension": 384, "metric": "euclidean"}})

    with pytest.raises(IndexConfigurationError, match="euclidean"):
        ensure_index(pc)


def test_verify_passes_on_a_matching_index(custom_config_file):
    custom_config_file()
    name = get_settings().resolved_index_name
    pc = FakePinecone({name: {"dimension": 384, "metric": "cosine"}})

    verify_index_configuration(pc, name)  # must not raise


def test_wait_until_ready_polls_until_the_index_reports_ready(custom_config_file):
    custom_config_file(index_ready_poll_s=0.001)
    name = get_settings().resolved_index_name
    pc = FakePinecone({name: {"dimension": 384, "metric": "cosine"}}, ready_after=2)

    wait_until_ready(pc, name)

    assert pc.describe_calls == 3


def test_wait_until_ready_times_out_instead_of_polling_forever(custom_config_file):
    custom_config_file(index_ready_timeout_s=0.01, index_ready_poll_s=0.001)
    name = get_settings().resolved_index_name
    pc = FakePinecone({name: {"dimension": 384, "metric": "cosine"}}, ready_after=10_000)

    with pytest.raises(TimeoutError, match="not ready"):
        wait_until_ready(pc, name)


def test_list_index_names_supports_the_names_method_shape(custom_config_file):
    custom_config_file()
    pc = FakePinecone({"a": {}, "b": {}}, names_via_method=True)
    assert sorted(list_index_names(pc)) == ["a", "b"]


def test_list_index_names_supports_the_plain_dict_shape(custom_config_file):
    """The hint notebook iterates dicts; the official solution calls .names(). Both ship."""
    custom_config_file()
    pc = FakePinecone({"a": {}, "b": {}}, names_via_method=False)
    assert sorted(list_index_names(pc)) == ["a", "b"]


def test_an_existing_index_that_is_still_initialising_is_waited_for(custom_config_file):
    custom_config_file(index_ready_poll_s=0.001)
    name = get_settings().resolved_index_name
    pc = FakePinecone({name: {"dimension": 384, "metric": "cosine"}}, ready_after=4)

    ensure_index(pc)

    assert pc.describe_calls > 4


def test_querying_a_missing_index_fails_and_does_not_create_it(custom_config_file):
    custom_config_file()
    pc = FakePinecone()
    with pytest.raises(KnowledgeBaseNotReadyError, match="does not exist"):
        open_populated_index(pc)
    assert pc.created == []


@pytest.mark.parametrize("vectors", [{}, {"other": {"a::0"}}])
def test_querying_an_empty_namespace_fails_and_names_the_ingest_step(custom_config_file, vectors):
    custom_config_file()
    name = get_settings().resolved_index_name
    pc = FakePinecone({name: {"dimension": 384, "metric": "cosine"}}, vectors=vectors)
    with pytest.raises(KnowledgeBaseNotReadyError, match="react_agent.retrieval.ingest"):
        open_populated_index(pc)


def test_querying_a_populated_namespace_returns_the_index(custom_config_file):
    custom_config_file()
    name = get_settings().resolved_index_name
    pc = FakePinecone({name: {"dimension": 384, "metric": "cosine"}}, vectors={"policies": {"a::0"}})
    assert open_populated_index(pc).name == name
