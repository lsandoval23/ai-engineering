"""The metadata interface forbids drift, and the golden set matches the corpus on disk."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from cloud_rag.config import get_settings
from cloud_rag.evaluate import load_golden_set
from cloud_rag.schemas import GOLDEN_TYPES, ChunkMetadata, GoldenCase, build_chunk_id

MIN_GOLDEN_CASES: int = 10

VALID_METADATA: dict[str, object] = {
    "source": "politica_vacaciones.md",
    "title": "Política de Vacaciones",
    "category": "rrhh",
    "section": "Días por antigüedad",
    "chunk_index": 0,
    "chunk_id": "politica_vacaciones.md::0",
    "char_count": 5,
    "content_hash": "abc123",
    "embedding_model": "intfloat/multilingual-e5-small|passage: ",
    "ingested_at": "2026-09-20T00:00:00+00:00",
    "text": "texto",
}


def test_chunk_metadata_accepts_the_canonical_shape():
    metadata = ChunkMetadata.model_validate(VALID_METADATA)
    assert metadata.chunk_id == build_chunk_id(metadata.source, metadata.chunk_index)


def test_chunk_metadata_forbids_extra_fields():
    """Schema drift fails here instead of failing a metadata filter silently later."""
    with pytest.raises(ValidationError):
        ChunkMetadata.model_validate({**VALID_METADATA, "page": 1})


def test_chunk_metadata_requires_the_full_text():
    payload = dict(VALID_METADATA)
    del payload["text"]
    with pytest.raises(ValidationError):
        ChunkMetadata.model_validate(payload)


def test_chunk_metadata_rejects_an_empty_source():
    with pytest.raises(ValidationError):
        ChunkMetadata.model_validate({**VALID_METADATA, "source": ""})


def test_build_chunk_id_is_deterministic():
    assert build_chunk_id("a.md", 3) == "a.md::3"


def test_golden_case_rejects_an_unknown_type():
    with pytest.raises(ValidationError):
        GoldenCase.model_validate(
            {"question": "q", "expected_document_id": "a.md", "type": "invented"}
        )


def test_golden_case_type_is_optional():
    case = GoldenCase.model_validate({"question": "q", "expected_document_id": "a.md"})
    assert case.type is None


def test_golden_set_file_parses_and_is_large_enough():
    golden_set = load_golden_set()
    assert len(golden_set) >= MIN_GOLDEN_CASES


def test_every_expected_document_exists_in_the_corpus():
    available = {path.name for path in get_settings().docs_path.glob("*.md")}
    missing = sorted(
        {case.expected_document_id for case in load_golden_set()} - available
    )
    assert not missing, f"golden set references documents that do not exist: {missing}"


def test_all_three_question_types_are_present():
    """A benchmark of one type cannot show what the hybrid adds over either baseline."""
    present = {case.type for case in load_golden_set()}
    assert set(GOLDEN_TYPES) <= present, f"missing types: {set(GOLDEN_TYPES) - present}"


def test_questions_are_unique():
    questions = [case.question for case in load_golden_set()]
    assert len(set(questions)) == len(questions)
