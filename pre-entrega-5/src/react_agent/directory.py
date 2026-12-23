"""Simulated HR directory: accent- and case-insensitive employee lookup over data/employees.json."""

from __future__ import annotations

import json
from pathlib import Path

from react_agent.knowledge_base import fold
from react_agent.schemas import EmployeeRecord


def _normalise(name: str) -> str:
    return " ".join(fold(name).split())


class EmployeeDirectory:
    """Read-only lookup of employee records by name."""

    def __init__(self, records: list[EmployeeRecord]) -> None:
        self._records = list(records)

    @classmethod
    def from_json(cls, path: Path) -> "EmployeeDirectory":
        """Load and validate every record of a JSON array file."""
        raw = json.loads(path.read_text(encoding="utf-8"))
        return cls([EmployeeRecord.model_validate(item) for item in raw])

    @property
    def records(self) -> list[EmployeeRecord]:
        """All records, in file order."""
        return list(self._records)

    def lookup(self, full_name: str) -> EmployeeRecord | list[EmployeeRecord] | None:
        """Find an employee by name.

        Returns the record on an exact full-name match (accents and case ignored), or on
        a partial match that identifies a single person; the list of candidates when a
        partial name matches several people; ``None`` when nobody matches.
        """
        wanted = _normalise(full_name)
        if not wanted:
            return None
        for record in self._records:
            if _normalise(record.full_name) == wanted:
                return record

        # Partial match: every word of the query appears as a word of the full name.
        wanted_words = wanted.split()
        candidates = [
            record
            for record in self._records
            if all(word in _normalise(record.full_name).split() for word in wanted_words)
        ]
        if not candidates:
            return None
        if len(candidates) == 1:
            return candidates[0]
        return candidates
