"""Recall@k and Precision@k: pure functions, no I/O, no keys, no network."""

from __future__ import annotations

from cloud_rag.evaluate import precision_at_k, recall_at_k

EXPECTED = "politica_vacaciones.md"
OTHER = "manual_api_atlas.md"


def test_recall_is_one_when_expected_document_is_retrieved():
    sources = [OTHER, EXPECTED, OTHER, OTHER, OTHER]
    assert recall_at_k(sources, EXPECTED, 5) == 1.0


def test_recall_is_zero_when_expected_document_is_absent():
    assert recall_at_k([OTHER] * 5, EXPECTED, 5) == 0.0


def test_recall_is_zero_for_no_results():
    assert recall_at_k([], EXPECTED, 5) == 0.0


def test_recall_ignores_results_beyond_k():
    # The expected document sits at position 6, outside the top 5.
    sources = [OTHER] * 5 + [EXPECTED]
    assert recall_at_k(sources, EXPECTED, 5) == 0.0


def test_precision_counts_every_matching_slot():
    sources = [EXPECTED, OTHER, EXPECTED, EXPECTED, OTHER]
    assert precision_at_k(sources, EXPECTED, 5) == 0.6


def test_precision_divides_by_k_not_by_the_number_of_results():
    """The guarantee: a short result list must not inflate precision.

    Two matches out of three returned is 0.4 against k=5, not 0.667.
    """
    sources = [EXPECTED, EXPECTED, OTHER]
    assert precision_at_k(sources, EXPECTED, 5) == 0.4


def test_precision_ignores_results_beyond_k():
    sources = [OTHER] * 5 + [EXPECTED, EXPECTED]
    assert precision_at_k(sources, EXPECTED, 5) == 0.0


def test_precision_is_zero_for_no_results():
    assert precision_at_k([], EXPECTED, 5) == 0.0


def test_precision_is_one_when_every_slot_matches():
    assert precision_at_k([EXPECTED] * 5, EXPECTED, 5) == 1.0


def test_precision_of_zero_k_is_zero_rather_than_a_division_error():
    assert precision_at_k([EXPECTED], EXPECTED, 0) == 0.0
