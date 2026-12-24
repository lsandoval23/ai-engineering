"""Employee directory lookup: exact, accent- and case-insensitive, ambiguous and missing."""

from __future__ import annotations

from datetime import date

from react_agent.schemas import EmployeeRecord


def test_exact_full_name_returns_the_record(directory):
    record = directory.lookup("Andrés Muñoz Peña")
    assert isinstance(record, EmployeeRecord)
    assert record.employee_id == "E-103"


def test_lookup_ignores_accents_case_and_spacing(directory):
    record = directory.lookup("  andres   MUNOZ pena ")
    assert isinstance(record, EmployeeRecord)
    assert record.full_name == "Andrés Muñoz Peña"


def test_shared_first_name_returns_the_candidates(directory):
    result = directory.lookup("Lucía")
    assert isinstance(result, list)
    assert {record.full_name for record in result} == {"Lucía Fernández Ortega", "Lucía Martín Gómez"}


def test_partial_name_matching_one_person_returns_that_record(directory):
    record = directory.lookup("Lucia Fernandez")
    assert isinstance(record, EmployeeRecord)
    assert record.employee_id == "E-101"


def test_unknown_name_returns_none(directory):
    assert directory.lookup("Ramiro Benítez") is None


def test_seniority_counts_completed_years(directory):
    record = directory.lookup("Tomás Herrera Vidal")  # hired on 2022-05-23
    assert record.seniority_on(date(2026, 5, 22)) == 3
    assert record.seniority_on(date(2026, 5, 23)) == 4
    assert record.seniority_on(date(2022, 1, 1)) == 0
