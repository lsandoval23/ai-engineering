"""Pydantic contracts: tool inputs (Spanish descriptions, sent to the LLM), records and trace models."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

DEFAULT_MAX_RESULTS: int = 3
NAME_MIN_LENGTH: int = 3
NAME_MAX_LENGTH: int = 120
QUERY_MIN_LENGTH: int = 3
QUERY_MAX_LENGTH: int = 300

TurnStatus = Literal["ok", "recursion_limit", "error"]
StepKind = Literal["human", "ai", "tool"]


# --- Tool inputs: the Field descriptions are part of the tool contract the LLM reads ---
class SearchKnowledgeBaseInput(BaseModel):
    """Arguments of the search_knowledge_base tool, without the configured upper bound.

    The tool uses ``build_search_input``, which adds the ``kb_max_results`` limit.
    """

    model_config = ConfigDict(extra="forbid")

    query: str = Field(
        min_length=QUERY_MIN_LENGTH,
        max_length=QUERY_MAX_LENGTH,
        description=(
            "Consulta en lenguaje natural, en español, sobre una política o procedimiento "
            "interno de Nimbus Logística. Incluye los términos concretos que importan "
            "(por ejemplo 'vacaciones por antigüedad', 'teletrabajo Soporte Tier-1', "
            "'acceso a producción bastion-nl')."
        ),
    )
    max_results: int = Field(default=DEFAULT_MAX_RESULTS, ge=1)


def build_search_input(limit: int) -> type[SearchKnowledgeBaseInput]:
    """The tool's input schema with ``max_results`` bounded by the configured limit."""
    return create_model(
        "SearchKnowledgeBaseInput",
        __base__=SearchKnowledgeBaseInput,
        max_results=(
            int,
            Field(
                default=min(DEFAULT_MAX_RESULTS, limit),
                ge=1,
                le=limit,
                description=f"Número máximo de fragmentos a devolver, entre 1 y {limit}.",
            ),
        ),
    )


class EmployeeLookupInput(BaseModel):
    """Arguments of the get_employee_record tool."""

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(
        min_length=NAME_MIN_LENGTH,
        max_length=NAME_MAX_LENGTH,
        description=(
            "Nombre completo de la persona empleada, con nombre y apellidos tal como los "
            "escribió el usuario (por ejemplo 'Andrés Muñoz Peña'). Las tildes y las "
            "mayúsculas no importan."
        ),
    )


# --- Domain records ---------------------------------------------------------------
class EmployeeRecord(BaseModel):
    """One row of the simulated HR directory (data/employees.json)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    employee_id: str = Field(pattern=r"^E-\d{3}$")
    full_name: str = Field(min_length=NAME_MIN_LENGTH)
    department: str = Field(min_length=1)
    role: str = Field(min_length=1)
    hire_date: date
    work_location: str = Field(min_length=1)
    employment_type: str = Field(min_length=1)

    def seniority_on(self, day: date) -> int:
        """Completed years of service on ``day`` (0 before the first anniversary)."""
        before_anniversary = (day.month, day.day) < (self.hire_date.month, self.hire_date.day)
        return max(0, day.year - self.hire_date.year - before_anniversary)


class KnowledgeSnippet(BaseModel):
    """One knowledge-base result as the tool presents it to the model."""

    model_config = ConfigDict(frozen=True)

    source: str
    section: str
    text: str
    rank: int = Field(ge=1)


# --- ReAct trace ------------------------------------------------------------------
class ToolCallRecord(BaseModel):
    """A tool call requested by the model."""

    id: str
    name: str
    args: dict[str, Any]


class TraceStep(BaseModel):
    """One message of a turn: the user input, a model step or a tool observation."""

    kind: StepKind
    content: str
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    tool_name: str | None = None
    tool_call_id: str | None = None


class TurnTrace(BaseModel):
    """Everything one turn of one thread did: the graded ReAct trace unit."""

    thread_id: str
    turn_index: int = Field(ge=1)
    provider: str
    model: str
    user_input: str
    steps: list[TraceStep]
    final_answer: str
    tool_call_count: int = Field(ge=0)
    status: TurnStatus
    started_at: str
    finished_at: str
