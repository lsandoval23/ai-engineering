"""Chunking over the real corpus: count, token ceiling, determinism and metadata validity."""

from __future__ import annotations

import tiktoken

from react_agent.config import get_settings
from react_agent.retrieval.ingest import (
    category_from_filename,
    clean_text,
    extract_title,
    load_chunks,
    load_documents,
    section_at,
    section_index,
    split_documents,
)
from react_agent.retrieval.schemas import ChunkMetadata

# The floor that keeps the metrics non-degenerate: with fewer chunks than a handful of
# top-5 slots, every retriever returns the whole corpus and no configuration can be
# told from any other. This was the Module 4 course notebook's central defect.
MIN_CHUNKS: int = 30


def test_corpus_produces_enough_chunks_for_a_selective_top_k():
    chunks = load_chunks()
    assert len(chunks) >= MIN_CHUNKS, (
        f"only {len(chunks)} chunks; below {MIN_CHUNKS} a top-5 stops being selective"
    )


def test_no_chunk_exceeds_the_configured_token_size():
    settings = get_settings()
    encoding = tiktoken.get_encoding(settings.token_encoding)
    oversized = [
        (chunk.metadata["chunk_id"], len(encoding.encode(chunk.page_content)))
        for chunk in load_chunks()
        if len(encoding.encode(chunk.page_content)) > settings.chunk_size_tokens
    ]
    assert not oversized, f"chunks above {settings.chunk_size_tokens} tokens: {oversized}"


def test_chunk_ids_are_unique():
    chunks = load_chunks()
    ids = [chunk.metadata["chunk_id"] for chunk in chunks]
    assert len(set(ids)) == len(ids)


def test_chunk_ids_and_texts_are_deterministic_across_runs():
    """Determinism is what makes the upsert idempotent: same id, same content, no growth."""
    first = load_chunks()
    second = load_chunks()
    assert [c.metadata["chunk_id"] for c in first] == [c.metadata["chunk_id"] for c in second]
    assert [c.page_content for c in first] == [c.page_content for c in second]
    assert [c.metadata["content_hash"] for c in first] == [c.metadata["content_hash"] for c in second]


def test_chunk_ids_follow_the_source_and_index_convention():
    for chunk in load_chunks():
        expected = f"{chunk.metadata['source']}::{chunk.metadata['chunk_index']}"
        assert chunk.metadata["chunk_id"] == expected


def test_chunk_index_restarts_at_zero_for_each_file():
    seen: dict[str, list[int]] = {}
    for chunk in load_chunks():
        seen.setdefault(chunk.metadata["source"], []).append(chunk.metadata["chunk_index"])
    for source, indices in seen.items():
        assert indices == list(range(len(indices))), f"{source} has non-contiguous indices"


def test_every_chunk_metadata_validates_against_the_schema():
    for chunk in load_chunks():
        metadata = ChunkMetadata.model_validate(chunk.metadata)
        # The original text travels inside the metadata.
        assert metadata.text == chunk.page_content
        assert metadata.char_count == len(chunk.page_content)


def test_every_chunk_carries_a_category_and_a_title():
    for chunk in load_chunks():
        assert chunk.metadata["category"] != "general", chunk.metadata["source"]
        assert chunk.metadata["title"], chunk.metadata["source"]


def test_most_chunks_carry_a_section():
    """Only each document's opening chunk, above its first H2, may have an empty section."""
    chunks = load_chunks()
    without_section = [c for c in chunks if not c.metadata["section"]]
    documents = {c.metadata["source"] for c in chunks}
    assert len(without_section) <= len(documents)


def test_clean_text_collapses_blank_lines_and_drops_duplicate_paragraphs():
    raw = "# T\n\n\n\nUno.   Dos.\n\nRepetido.\n\nRepetido.\n"
    cleaned = clean_text(raw)
    assert "\n\n\n" not in cleaned
    assert cleaned.count("Repetido.") == 1
    assert "Uno. Dos." in cleaned


def test_clean_text_keeps_repeated_headings():
    cleaned = clean_text("## Errores\n\nA.\n\n## Errores\n\nB.")
    assert cleaned.count("## Errores") == 2


def test_extract_title_reads_the_h1():
    assert extract_title("# Política de Vacaciones\n\nTexto.") == "Política de Vacaciones"
    assert extract_title("Sin encabezado") == ""


def test_category_is_derived_from_the_file_name():
    assert category_from_filename("politica_seguridad_informatica.md") == "seguridad"
    assert category_from_filename("manual_api_atlas.md") == "api"
    assert category_from_filename("politica_vacaciones.md") == "rrhh"
    assert category_from_filename("otro_documento.md") == "general"


def test_section_at_returns_the_nearest_preceding_heading():
    text = "# T\n\nIntro.\n\n## Primera\n\nA.\n\n## Segunda\n\nB."
    sections = section_index(text)
    assert section_at(sections, 0) == ""
    assert section_at(sections, text.index("A.")) == "Primera"
    assert section_at(sections, text.index("B.")) == "Segunda"


def test_split_documents_is_the_path_both_retrievers_share():
    """load_chunks must be exactly split_documents(load_documents()), with no extra step."""
    direct = split_documents(load_documents())
    via_helper = load_chunks()
    assert [c.page_content for c in direct] == [c.page_content for c in via_helper]


def test_no_chunk_is_cut_when_sent_to_the_model():
    """A cut snippet hides the answer and the agent loops searching for it."""
    longest = max(len(chunk.page_content) for chunk in load_chunks())
    assert get_settings().kb_snippet_chars >= longest


def test_the_context_window_holds_a_full_turn_of_searches():
    """Trimming inside a turn would drop the user's own question (about 4 characters per token)."""
    settings = get_settings()
    longest = max(len(chunk.page_content) for chunk in load_chunks())
    worst_case = settings.max_tool_rounds_hint * settings.kb_max_results * longest / 4
    assert settings.max_context_tokens > worst_case
