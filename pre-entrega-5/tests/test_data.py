"""Data files: the HR directory validates and joins with the policies present in data/docs."""

from __future__ import annotations

import json
from datetime import date

from react_agent.config import get_settings
from react_agent.schemas import EmployeeRecord

REQUIRED_POLICIES: tuple[str, ...] = (
    "politica_vacaciones.md",
    "politica_teletrabajo.md",
    "politica_gestion_accesos.md",
    "politica_seguridad_informatica.md",
)


def _employees(directory):
    return directory.records


def test_employees_json_validates_and_has_6_to_8_people(directory):
    records = _employees(directory)
    assert 6 <= len(records) <= 8
    assert len({record.employee_id for record in records}) == len(records)


def test_two_employees_share_a_first_name(directory):
    first_names = [record.full_name.split()[0] for record in _employees(directory)]
    assert any(first_names.count(name) >= 2 for name in first_names)


def test_failure_demo_name_is_absent(directory):
    assert directory.lookup("Ramiro Benítez") is None


def test_seniority_covers_every_vacation_tier(directory):
    """14 days (< 4 years), 21 (4-7) and 28 (8+): the join with politica_vacaciones.md."""
    years = [record.seniority_on(date(2026, 1, 1)) for record in _employees(directory)]
    assert any(y < 4 for y in years) and any(4 <= y < 8 for y in years) and any(y >= 8 for y in years)


def test_an_employee_joins_the_remote_work_exclusion(directory):
    assert any("Tier-1" in record.role for record in _employees(directory))


def test_required_policies_exist(offline_config):
    docs = get_settings().docs_path
    for name in REQUIRED_POLICIES:
        assert (docs / name).is_file(), name
    assert "Días por antigüedad" in (docs / "politica_vacaciones.md").read_text(encoding="utf-8")
    assert "Soporte Tier-1" in (docs / "politica_teletrabajo.md").read_text(encoding="utf-8")


def test_fake_knowledge_base_snippets_come_from_the_docs(offline_config):
    settings = get_settings()
    entries = json.loads(settings.fake_kb_file.read_text(encoding="utf-8"))
    assert 6 <= len(entries) <= 10
    for entry in entries:
        assert set(entry) == {"source", "section", "text"}
        document = (settings.docs_path / entry["source"]).read_text(encoding="utf-8")
        assert f"## {entry['section']}" in document


def test_records_round_trip_through_the_schema(directory):
    for record in _employees(directory):
        assert EmployeeRecord.model_validate(record.model_dump()) == record
