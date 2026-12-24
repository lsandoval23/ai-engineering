"""Tools: Pydantic bounds, ERROR strings for expected failures, timeout and retriever failure."""

from __future__ import annotations

import asyncio

import pytest
from pydantic import ValidationError

from react_agent.schemas import EmployeeLookupInput, KnowledgeSnippet, SearchKnowledgeBaseInput, build_search_input
from react_agent.tools import build_tools


def by_name(tools):
    return {tool.name: tool for tool in tools}


def test_both_tools_expose_their_pydantic_schema_and_a_spanish_description(tools):
    named = by_name(tools)
    assert set(named) == {"search_knowledge_base", "get_employee_record"}
    assert issubclass(named["search_knowledge_base"].args_schema, SearchKnowledgeBaseInput)
    assert named["get_employee_record"].args_schema is EmployeeLookupInput
    assert "Úsala" in named["search_knowledge_base"].description
    assert "ANTES de search_knowledge_base" in named["get_employee_record"].description


@pytest.mark.parametrize(
    "payload",
    [
        {"query": "ab"},
        {"query": "x" * 301},
        {"query": "vacaciones", "max_results": 0},
        {"query": "vacaciones", "max_results": 50},
        {"query": "vacaciones", "drop_tables": True},
    ],
)
def test_search_schema_rejects_out_of_bounds_input(payload):
    with pytest.raises(ValidationError):
        build_search_input(5).model_validate(payload)


@pytest.mark.parametrize("payload", [{"full_name": "Al"}, {"full_name": "x" * 121}, {}])
def test_employee_schema_rejects_bad_input(payload):
    with pytest.raises(ValidationError):
        EmployeeLookupInput.model_validate(payload)


async def test_tool_invocation_validates_arguments(tools):
    with pytest.raises(ValidationError):
        await by_name(tools)["search_knowledge_base"].ainvoke({"query": "vacaciones", "max_results": 99})


async def test_employee_record_is_returned_as_key_value_lines(tools):
    result = await by_name(tools)["get_employee_record"].ainvoke({"full_name": "andres munoz pena"})
    assert "id: E-103" in result
    assert "antiguedad_anios_hoy: 5" in result


async def test_missing_employee_returns_an_error_string(tools):
    result = await by_name(tools)["get_employee_record"].ainvoke({"full_name": "Ramiro Benítez"})
    assert result.startswith("ERROR: no existe")


async def test_ambiguous_employee_lists_the_candidates(tools):
    result = await by_name(tools)["get_employee_record"].ainvoke({"full_name": "Lucía"})
    assert result.startswith("ERROR: nombre ambiguo")
    assert "Lucía Fernández Ortega" in result and "Lucía Martín Gómez" in result


async def test_search_returns_numbered_snippets_with_their_source(tools):
    result = await by_name(tools)["search_knowledge_base"].ainvoke(
        {"query": "días de vacaciones por antigüedad", "max_results": 2}
    )
    assert result.startswith("[1] source: politica_vacaciones.md")
    assert "[3]" not in result


async def test_empty_search_returns_an_error_string(tools):
    result = await by_name(tools)["search_knowledge_base"].ainvoke({"query": "zzzz qqqq wwww"})
    assert result.startswith("ERROR: no se encontraron resultados")


class SlowKnowledgeBase:
    async def search(self, query: str, max_results: int) -> list[KnowledgeSnippet]:
        await asyncio.sleep(5)
        return []


class BrokenKnowledgeBase:
    async def search(self, query: str, max_results: int) -> list[KnowledgeSnippet]:
        raise ConnectionError("pinecone.internal.example:443 refused")


class BuggyKnowledgeBase:
    async def search(self, query: str, max_results: int) -> list[KnowledgeSnippet]:
        raise KeyError("secret-internal-detail")


async def test_knowledge_base_timeout_returns_an_error_string(custom_config_file, directory):
    custom_config_file(tool_timeout_seconds=0.05)
    tool = by_name(build_tools(SlowKnowledgeBase(), directory))["search_knowledge_base"]
    result = await tool.ainvoke({"query": "vacaciones"})
    assert result.startswith("ERROR:") and "no respondió" in result


async def test_retriever_failure_returns_an_error_without_internals(directory):
    tool = by_name(build_tools(BrokenKnowledgeBase(), directory))["search_knowledge_base"]
    result = await tool.ainvoke({"query": "vacaciones"})
    assert result.startswith("ERROR:")
    assert "pinecone.internal" not in result


async def test_unexpected_failure_is_caught_and_hides_the_exception_text(directory):
    tool = by_name(build_tools(BuggyKnowledgeBase(), directory))["search_knowledge_base"]
    result = await tool.ainvoke({"query": "vacaciones"})
    assert result.startswith("ERROR:")
    assert "secret-internal-detail" not in result


async def test_record_gives_the_seniority_on_1_january_that_the_vacation_policy_uses(tools):
    """Hired on 2022-05-23: 4 years today, but 3 on 1 January, so 14 vacation days and not 21."""
    result = await by_name(tools)["get_employee_record"].ainvoke({"full_name": "Tomás Herrera Vidal"})
    assert "antiguedad_anios_hoy: 4" in result
    assert "antiguedad_anios_a_1_de_enero_de_2026: 3" in result
