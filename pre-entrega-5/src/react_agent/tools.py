"""The agent's two async tools, built as closures over their dependencies (nothing in graph state)."""

from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Callable

from langchain_core.tools import BaseTool, tool

from react_agent.config import get_settings
from react_agent.directory import EmployeeDirectory
from react_agent.knowledge_base import KnowledgeBase
from react_agent.logging_config import log_call
from react_agent.schemas import EmployeeLookupInput, EmployeeRecord, build_search_input

logger = logging.getLogger(__name__)

# Failures a retriever is expected to raise: network, file system, bad configuration
# (missing key) and SDK runtime errors. Anything else is caught by the last resort.
RETRIEVER_ERRORS: tuple[type[Exception], ...] = (ConnectionError, OSError, ValueError, RuntimeError)

RECORD_LABELS: tuple[tuple[str, str], ...] = (
    ("employee_id", "id"),
    ("full_name", "nombre"),
    ("department", "departamento"),
    ("role", "puesto"),
    ("hire_date", "fecha_alta"),
    ("work_location", "ubicacion"),
    ("employment_type", "tipo_contrato"),
)


def format_record(record: EmployeeRecord, today: date) -> str:
    """Render a record as compact Spanish ``key: value`` lines for the model.

    Seniority is computed from the hire date and given twice, because the vacation policy
    counts it on 1 January: whoever has an anniversary during the year changes tier only
    in the following one.
    """
    values = record.model_dump()
    lines = [f"{label}: {values[field]}" for field, label in RECORD_LABELS]
    january_first = date(today.year, 1, 1)
    lines.append(f"antiguedad_anios_hoy: {record.seniority_on(today)}")
    lines.append(f"antiguedad_anios_a_1_de_enero_de_{today.year}: {record.seniority_on(january_first)}")
    return "\n".join(lines)


def build_tools(
    kb: KnowledgeBase, directory: EmployeeDirectory, today: Callable[[], date] = date.today
) -> list[BaseTool]:
    """Create the tools bound to this knowledge base and directory.

    ``today`` is the clock used to compute seniority; tests pass a fixed date.
    """
    settings = get_settings()
    timeout_seconds = settings.tool_timeout_seconds
    log_interval = settings.wait_log_interval_seconds
    waiting_hint = f"tool timeout {timeout_seconds:.0f}s"

    @tool(args_schema=build_search_input(settings.kb_max_results))
    async def search_knowledge_base(query: str, max_results: int = 3) -> str:
        """Busca en la base de conocimiento interna de Nimbus Logística: políticas y
        procedimientos de la empresa (vacaciones y permisos, teletrabajo, gestión de
        accesos, acceso remoto y VPN, seguridad informática, uso de dispositivos,
        protección de datos, gastos de viaje, formación, onboarding, continuidad de
        negocio, despliegues, runbooks y manuales de API).

        Úsala para CUALQUIER pregunta sobre normas, derechos, plazos o procedimientos de
        la empresa, y SIEMPRE antes de afirmar un dato de una política: no respondas de
        memoria. Si la respuesta depende de una persona concreta, consulta primero su
        ficha con get_employee_record y busca después con los datos obtenidos
        (antigüedad, departamento, puesto o ubicación).

        Devuelve fragmentos numerados con el documento de origen (source) y la sección;
        cita el source en tu respuesta. Si algo falla devuelve un texto que empieza por
        "ERROR:"; en ese caso reformula la consulta una vez o informa al usuario.
        """
        try:
            async with (
                asyncio.timeout(timeout_seconds),
                log_call(logger, f"tool search_knowledge_base({query!r})", log_interval,
                         waiting_hint) as call,
            ):
                snippets = await kb.search(query, max_results)
                call.detail = f"{len(snippets)} snippets"
        except TimeoutError:
            logger.warning("search_knowledge_base timed out after %.1fs", timeout_seconds)
            return (f"ERROR: la base de conocimiento no respondió en {timeout_seconds:.0f} "
                    "segundos. Inténtalo de nuevo más tarde o reformula la consulta.")
        except RETRIEVER_ERRORS as exc:
            logger.error("search_knowledge_base failed: %s", type(exc).__name__)
            return ("ERROR: la base de conocimiento no está disponible en este momento. "
                    "Informa al usuario de que no se pudo consultar la política.")
        except Exception:  # noqa: BLE001 - last resort; the exception text never reaches the model
            logger.exception("search_knowledge_base raised an unexpected error")
            return "ERROR: fallo inesperado al consultar la base de conocimiento."

        if not snippets:
            return (f"ERROR: no se encontraron resultados para '{query}'. Reformula la consulta "
                    "con otros términos (por ejemplo el nombre de la política).")
        blocks = [
            f"[{snippet.rank}] source: {snippet.source} | sección: {snippet.section or '(inicio)'}\n"
            f"{snippet.text}"
            for snippet in snippets
        ]
        return "\n\n".join(blocks)

    @tool(args_schema=EmployeeLookupInput)
    async def get_employee_record(full_name: str) -> str:
        """Consulta el directorio de Personas de Nimbus Logística y devuelve la ficha de
        una persona empleada: id, nombre, departamento, puesto, fecha de alta,
        ubicación/modalidad de trabajo, tipo de contrato y antigüedad en años completos.

        La antigüedad aparece dos veces: a día de hoy y a 1 de enero del año en curso.
        Usa la fecha que indique la política: la de vacaciones se calcula SIEMPRE con la
        antigüedad a 1 de enero.

        Úsala siempre que el usuario nombre a una persona empleada y la respuesta
        dependa de su antigüedad, ubicación, departamento, puesto o contrato, y llámala
        ANTES de search_knowledge_base, para buscar después la política con esos datos.

        Si el nombre es ambiguo devuelve "ERROR: nombre ambiguo" con las personas
        candidatas; si no existe devuelve "ERROR: no existe ...". En ambos casos pide al
        usuario el nombre completo; no inventes datos.
        """
        try:
            async with (
                asyncio.timeout(timeout_seconds),
                log_call(logger, f"tool get_employee_record({full_name!r})", log_interval,
                         waiting_hint) as call,
            ):
                result = await asyncio.to_thread(directory.lookup, full_name)
                if result is None:
                    call.detail = "not found"
                elif isinstance(result, list):
                    call.detail = f"ambiguous, {len(result)} candidates"
                else:
                    call.detail = f"found {result.employee_id}"
        except TimeoutError:
            logger.warning("get_employee_record timed out after %.1fs", timeout_seconds)
            return "ERROR: el directorio de Personas no respondió a tiempo. Inténtalo de nuevo."

        if result is None:
            return (f"ERROR: no existe ninguna persona empleada llamada '{full_name}' en el "
                    "directorio. Pide al usuario el nombre completo y correcto.")
        if isinstance(result, list):
            names = "; ".join(record.full_name for record in result)
            return (f"ERROR: nombre ambiguo, '{full_name}' coincide con varias personas: {names}. "
                    "Pide al usuario que indique el nombre completo.")
        return format_record(result, today())

    return [get_employee_record, search_knowledge_base]
