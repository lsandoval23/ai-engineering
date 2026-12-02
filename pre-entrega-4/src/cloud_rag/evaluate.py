"""Recall@5 / Precision@5 over the JSON golden set, with BM25-only and vector-only baselines."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Sequence

from cloud_rag.config import get_settings
from cloud_rag.schemas import EvaluationReport, GoldenCase, QuestionResult

if TYPE_CHECKING:  # pragma: no cover - import kept out of the runtime path
    from cloud_rag.retriever import RAGSystem

logger = logging.getLogger(__name__)

VARIANT_LABELS: dict[str, str] = {
    "bm25": "BM25 only",
    "vector": "Vector only",
    "hybrid": "Hybrid (RRF)",
}


def load_golden_set(path: Path | None = None) -> list[GoldenCase]:
    """Read and validate the benchmark questions."""
    location = path or get_settings().golden_set_file
    raw = json.loads(location.read_text(encoding="utf-8"))
    return [GoldenCase.model_validate(item) for item in raw]


def recall_at_k(retrieved_sources: Sequence[str], expected: str, k: int) -> float:
    """1.0 if the expected document appears among the first k results, else 0.0.

    This is the course's definition ("is the correct document among the 5 retrieved?").
    With exactly one relevant document per question it equals textbook recall.
    """
    return 1.0 if expected in list(retrieved_sources)[:k] else 0.0


def precision_at_k(retrieved_sources: Sequence[str], expected: str, k: int) -> float:
    """Share of the k slots filled by the expected document.

    The denominator is k, not the number of results returned. The brief asks for "what
    percentage of the 5 retrieved"; dividing by len(results) silently inflates the
    score whenever fewer than k come back.
    """
    if k <= 0:
        return 0.0
    matches = sum(1 for source in list(retrieved_sources)[:k] if source == expected)
    return matches / k


def evaluate(
    rag_system: "RAGSystem",
    golden_set: Sequence[GoldenCase],
    k: int | None = None,
) -> EvaluationReport:
    """Run every golden case through the retriever and compute both metrics."""
    top_k = k if k is not None else get_settings().top_k
    results: list[QuestionResult] = []

    for case in golden_set:
        chunks = rag_system.get_top_k(case.question)
        sources = [chunk.source for chunk in chunks]
        results.append(
            QuestionResult(
                question=case.question,
                expected_document_id=case.expected_document_id,
                retrieved_sources=sources,
                recall_at_k=recall_at_k(sources, case.expected_document_id, top_k),
                precision_at_k=precision_at_k(sources, case.expected_document_id, top_k),
                type=case.type,
            )
        )

    count = len(results) or 1
    return EvaluationReport(
        variant=rag_system.variant,
        k=top_k,
        results=results,
        mean_recall_at_k=sum(r.recall_at_k for r in results) / count,
        mean_precision_at_k=sum(r.precision_at_k for r in results) / count,
    )


def summarise_by_type(report: EvaluationReport) -> dict[str, tuple[int, float, float]]:
    """Per-question-type means: (count, mean recall, mean precision)."""
    buckets: dict[str, list[QuestionResult]] = {}
    for result in report.results:
        buckets.setdefault(result.type or "untyped", []).append(result)
    return {
        name: (
            len(group),
            sum(r.recall_at_k for r in group) / len(group),
            sum(r.precision_at_k for r in group) / len(group),
        )
        for name, group in sorted(buckets.items())
    }


def format_report(report: EvaluationReport) -> str:
    """The per-question detail plus the means, for one variant."""
    k = report.k
    lines: list[str] = []
    label = VARIANT_LABELS.get(report.variant, report.variant)
    lines.append("")
    lines.append("=" * 78)
    lines.append(f"{label}  -  {len(report.results)} questions, k={k}")
    lines.append("=" * 78)

    for result in report.results:
        mark = "OK  " if result.hit else "MISS"
        lines.append("")
        lines.append(f"[{mark}] {result.question}")
        lines.append(f"       expected : {result.expected_document_id}")
        lines.append(f"       retrieved: {', '.join(result.retrieved_sources) or '(nothing)'}")
        lines.append(
            f"       Recall@{k}: {result.recall_at_k:.2f}   "
            f"Precision@{k}: {result.precision_at_k:.2f}"
        )

    lines.append("")
    lines.append("-" * 78)
    lines.append(f"MEAN Recall@{k}:    {report.mean_recall_at_k:.3f}")
    lines.append(f"MEAN Precision@{k}: {report.mean_precision_at_k:.3f}")

    by_type = summarise_by_type(report)
    if len(by_type) > 1:
        lines.append("")
        lines.append(f"{'By question type':<16}{'n':>4}{'Recall@' + str(k):>14}{'Precision@' + str(k):>16}")
        for name, (count, recall, precision) in by_type.items():
            lines.append(f"{name:<16}{count:>4}{recall:>14.3f}{precision:>16.3f}")
    return "\n".join(lines)


def format_comparison(reports: Sequence[EvaluationReport]) -> str:
    """The BM25-only / vector-only / hybrid table: the point of the whole exercise."""
    if not reports:
        return ""
    k = reports[0].k
    lines: list[str] = []
    lines.append("")
    lines.append("=" * 78)
    lines.append("RETRIEVER COMPARISON")
    lines.append("=" * 78)
    lines.append(f"{'Variant':<16}{'Recall@' + str(k):>14}{'Precision@' + str(k):>16}")
    lines.append("-" * 78)
    for report in reports:
        label = VARIANT_LABELS.get(report.variant, report.variant)
        lines.append(
            f"{label:<16}{report.mean_recall_at_k:>14.3f}{report.mean_precision_at_k:>16.3f}"
        )
    lines.append("")
    lines.append(
        "Fusion is EnsembleRetriever's weighted Reciprocal Rank Fusion. Raw BM25 and "
        "cosine scores are never added: they do not share a scale."
    )
    return "\n".join(lines)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Command-line flags of ``python -m cloud_rag.evaluate``."""
    parser = argparse.ArgumentParser(
        description="Evaluate retrieval over data/golden_set.json (Recall@5 and Precision@5)."
    )
    parser.add_argument(
        "--weights",
        nargs=2,
        type=float,
        metavar=("BM25", "VECTOR"),
        help="RRF weights for the hybrid retriever (default: from config.yaml)",
    )
    parser.add_argument(
        "--json",
        dest="json_path",
        type=Path,
        help="also write the full report of every variant to this JSON file",
    )
    parser.add_argument(
        "--no-baselines",
        action="store_true",
        help="evaluate only the hybrid retriever, skipping the two baselines",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Entry point: ``python -m cloud_rag.evaluate [--weights B V] [--json OUT]``."""
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    args = parse_args(argv)
    settings = get_settings()

    # Imported here, not at module level, so the pure metric functions above can be
    # tested without pulling in LangChain, Pinecone or an embedding model.
    from cloud_rag.retriever import RAGSystem

    golden_set = load_golden_set()
    weights = tuple(args.weights) if args.weights else None

    print(
        f"Index '{settings.resolved_index_name}' namespace '{settings.namespace}' "
        f"| provider={settings.embedding_provider} ({settings.embedding_model_name}, "
        f"{settings.embedding_dimension}d) | {len(golden_set)} questions | k={settings.top_k}"
    )

    # The chunks are loaded once and shared, so the BM25 baseline and the hybrid's BM25
    # half are built from identical input.
    from cloud_rag.ingest import load_chunks

    chunks = load_chunks()

    reports: list[EvaluationReport] = []
    if not args.no_baselines:
        reports.append(evaluate(RAGSystem.bm25_only(chunks=chunks), golden_set))
        reports.append(evaluate(RAGSystem.vector_only(), golden_set))
    reports.append(evaluate(RAGSystem(weights=weights, chunks=chunks), golden_set))

    for report in reports:
        print(format_report(report))
    if len(reports) > 1:
        print(format_comparison(reports))

    if args.json_path:
        payload = [report.model_dump() for report in reports]
        args.json_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"\nFull report written to {args.json_path}")


if __name__ == "__main__":
    main()
