# Pre-Entrega 4 — Scalable cloud RAG system with Pinecone

A **hybrid retrieval module** over 22 Spanish technical documents of a fictional
logistics company ("Nimbus"): it ingests them into a **Pinecone Serverless** index with
a strict metadata schema, retrieves the top 5 chunks by combining **BM25** (lexical)
with **vector search** (semantic) through LangChain's `EnsembleRetriever`, and measures
**Recall@5** and **Precision@5** over a golden set of 13 questions.

```
data/docs/*.md ──▶ clean ──▶ token chunking (600/100, cl100k) ──▶ 77 chunks
                                            │
                        ┌───────────────────┴───────────────────┐
                        ▼                                       ▼
              BM25Retriever (tokenize_es)          PineconeVectorStore (384-d)
                        │                                       │
                        └──────────▶ EnsembleRetriever ◀────────┘
                                   (weighted RRF, id_key)
                                            │
                                            ▼
                             RAGSystem.get_top_k(query) -> 5 chunks
                                            │
                                            ▼
                    evaluate.py ──▶ Recall@5 / Precision@5 + baselines
```

**Retrieval only:** there is no LLM answer generation. The deliverable is the retrieval
pipeline and its measurement.

All code (identifiers, comments, docstrings, logs) is in English. Spanish appears only
where an end user reads it: the documents in `data/docs/`, the golden-set questions and
the category values.

## Requirements

- **Python 3.12**
- A **Pinecone** account and API key (free tier is enough) — <https://app.pinecone.io>
- An **OpenAI** API key *only* if you switch to the `openai` embedding provider. The
  default provider is local and keyless.
- Disk and patience for the first run: installing `sentence-transformers` pulls
  **torch (~2.5 GB)**, and the first execution downloads the embedding model
  **`intfloat/multilingual-e5-small` (~470 MB)** plus tiktoken's `cl100k_base` table.
  Everything after that is cached and offline.

## Setup

```bash
cd pre-entrega-4
py -3.12 -m venv .venv
.venv/Scripts/activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env            # then fill in PINECONE_API_KEY
```

> If `from pinecone import Pinecone` fails, the legacy package is shadowing the current
> one: `pip uninstall -y pinecone-client` and reinstall.

## Replicating the Pinecone index

This is the section the brief asks for. The index is **created by the code**, not by
hand in the console.

| Setting | Value |
|---|---|
| Index name | `cloud-rag-hybrid-local` (base `INDEX_NAME` + the provider) |
| Dimension | **384** with the `local` provider, **1536** with `openai` |
| Metric | `cosine` |
| Type | Serverless |
| Cloud / region | `aws` / `us-east-1` |
| Namespace | `dev` |

The index name always carries the provider suffix. Two embedding models never share an
index: their vectors are not comparable even at equal dimension, and here the
dimensions differ outright, so a shared index would fail on the first upsert.

```bash
python -m cloud_rag.ingest --dry-run   # offline: chunk breakdown, no Pinecone call
python -m cloud_rag.index_setup        # create if missing, validate if present
python -m cloud_rag.ingest             # embed and upsert in batches of 100
python -m cloud_rag.ingest             # run it twice: the vector count must not change
python -m cloud_rag.evaluate           # Recall@5 / Precision@5 + baseline comparison
pytest                                 # offline suite; add -m integration with a key
```

`index_setup` creates the index only when it is missing, polls `status["ready"]` before
returning, and raises `IndexConfigurationError` when an index of that name already
exists with a different dimension or metric — naming both values, rather than letting a
384-d vector reach a 1536-d index mid-batch.

### Switching the embedding provider

```bash
EMBEDDING_PROVIDER=openai python -m cloud_rag.index_setup
EMBEDDING_PROVIDER=openai python -m cloud_rag.ingest
EMBEDDING_PROVIDER=openai python -m cloud_rag.evaluate
```

This creates and fills a **separate** index, `cloud-rag-hybrid-openai`, at 1536
dimensions. Nothing needs to be deleted and the two never mix.

Providers live in one registry, `EMBEDDING_MODELS` in `src/cloud_rag/config.py`. It is
the only place a model name or a dimension is written; the index dimension is derived
from it. Adding the course notebook's `all-MiniLM-L6-v2` is one more entry there.

## Chunking

| Parameter | Value |
|---|---|
| Unit | `cl100k_base` tokens (set explicitly) |
| Chunk size | 600 tokens (the brief's range is 500–800) |
| Overlap | 100 tokens |
| Splitter | `RecursiveCharacterTextSplitter.from_tiktoken_encoder` |
| Separators | `\n## `, `\n\n`, `\n`, `. `, ` `, `` |
| Result | **77 chunks** from 22 documents |

`encoding_name` is passed explicitly on purpose: omitted, langchain-text-splitters
defaults to GPT-2 counts, so "600 tokens" would not be the 600 tokens anyone means.

**`split_documents` is the single chunking path.** The BM25 retriever consumes exactly
the same output as the Pinecone ingest, so both retrievers see byte-identical chunks —
otherwise the ensemble would treat one chunk from two retrievers as two documents and
neither would receive the fused boost.

### A note on two different token units

Chunking counts **cl100k** tokens; the local model's window is **512 XLM-R
sentencepiece** tokens. Different units, so the truncation check uses the model's own
tokenizer rather than tiktoken. At 600-token chunks, **1 of the 77 chunks** exceeds the
window and has its tail clipped when embedded; `ingest` prints that count on every run.

For comparison, the course notebook's `all-MiniLM-L6-v2` stops at 256 word pieces, so
roughly the last two thirds of *every* full chunk never reached the vector — silently.

## Metadata schema

Every chunk's metadata is built through one Pydantic model, `ChunkMetadata`, with
`extra="forbid"`. That is the anti-schema-drift measure: a field renamed in one pipeline
and not in another fails validation here instead of failing a metadata filter silently.

| Field | Meaning |
|---|---|
| `source` | File name, e.g. `politica_vacaciones.md` — the unit of relevance |
| `title` | The document's H1 |
| `category` | `seguridad`, `api`, `infraestructura`, `operaciones`, `rrhh` |
| `section` | Nearest H2 above the chunk |
| `chunk_index` | Position within the file, from 0 |
| `chunk_id` | `f"{source}::{chunk_index}"` — also the Pinecone vector id |
| `char_count` | Length of the chunk |
| `content_hash` | First 16 hex chars of the text's SHA-256 |
| `embedding_model` | Model and document prefix that produced the vector |
| `ingested_at` | ISO 8601, UTC |
| `text` | **The full chunk text**, so a query returns vector + text + source |

There is no `page` field. The brief names one, but it only makes sense for paginated
sources; this corpus is Markdown, and `section` is its structural analogue.

**Idempotency:** `chunk_id` is the vector id, so re-running ingest overwrites the same
records instead of adding new ones. The course notebook passes no ids, the wrapper
generates `uuid4`, and its own recorded output shows a 4-chunk corpus growing to 16
vectors across runs.

### Metadata filtering

```python
from cloud_rag.retriever import RAGSystem
rag = RAGSystem(metadata_filter={"category": {"$eq": "rrhh"}})
rag.get_top_k("¿Cuántos días de vacaciones me corresponden?")
```

## The golden set

`data/golden_set.json` — 13 cases. The JSON keys are English by repo convention; the
brief's Spanish keys map as **`pregunta` → `question`** and **`documento_id_esperado` →
`expected_document_id`**.

```json
{
  "question": "¿Qué significa el código ERR-4012?",
  "expected_document_id": "catalogo_codigos_error.md",
  "type": "exact_term"
}
```

`type` is optional and drives the per-type breakdown in the report:

| Type | Count | What it tests |
|---|---|---|
| `exact_term` | 5 | Acronyms, error codes, product names — BM25 territory |
| `paraphrase` | 5 | Questions sharing no content word with the target — vector territory |
| `distractor` | 3 | Wording that overlaps the *wrong* document |

The corpus is built to make these separable: each distinctive term (`SEC-07`,
`ERR-4012`, `VPN-CORP`, `nimbusctl`, `X-Atlas-Key`) appears in exactly one document,
while three pairs of documents deliberately share vocabulary
(`seguridad`↔`acceso_remoto`, `api_atlas`↔`codigos_error`, `runbook`↔`sla`).

## Metrics

| Metric | Definition here |
|---|---|
| **Recall@5** | 1.0 if the expected document appears among the 5 retrieved, else 0.0 |
| **Precision@5** | Matching results among the first 5, **divided by k = 5** |

Relevance is **document-level**: a chunk counts when its `source` equals the expected
document id, which is how the course defines it.

Two choices worth stating. Recall@5 is the course's hit-rate definition ("is the correct
document among the 5 retrieved?"); with exactly one relevant document per question it
coincides with textbook recall. And Precision@5 divides by **k**, not by the number of
results returned — the brief says "what percentage of *the 5* retrieved", and dividing
by `len(results)` silently inflates the score whenever fewer than 5 come back.

Because a document contributes 3–5 chunks and k is 5, Precision@5 is bounded well below
1.0 by construction. Read it as a *relative* signal between variants.

## Evaluation output

Recorded on 2026-09-21 against `cloud-rag-hybrid-local` (77 chunks, 22 documents,
namespace `dev`, provider `local` / multilingual-e5-small / 384-d).

```text
==============================================================================
RETRIEVER COMPARISON
==============================================================================
Variant               Recall@5     Precision@5
------------------------------------------------------------------------------
BM25 only                0.538           0.277
Vector only              0.846           0.431
Hybrid (RRF)             0.846           0.369
```

Per question type, all three variants:

| Type | n | BM25 R@5 | Vector R@5 | Hybrid R@5 | BM25 P@5 | Vector P@5 | Hybrid P@5 |
|---|---|---|---|---|---|---|---|
| `exact_term` | 5 | 1.000 | 1.000 | 1.000 | 0.600 | 0.680 | 0.640 |
| `paraphrase` | 5 | 0.000 | 0.600 | 0.600 | 0.000 | 0.280 | 0.160 |
| `distractor` | 3 | 0.667 | 1.000 | 1.000 | 0.200 | 0.267 | 0.267 |

Weight sweep on the hybrid (`--weights BM25 VECTOR`):

| Weights | Recall@5 | Precision@5 |
|---|---|---|
| 0.7 / 0.3 | 0.615 | 0.308 |
| 0.5 / 0.5 (default) | 0.846 | 0.369 |
| 0.3 / 0.7 | 0.846 | 0.400 |
| 0.2 / 0.8 | 0.846 | 0.400 |

### What these numbers actually say

**The metrics discriminate.** The three variants differ on both metrics, and the
per-type breakdown separates cleanly: BM25 scores 1.000 on exact terms and **0.000 on
paraphrases**, which is the textbook lexical-versus-semantic split. That alone is the
thing the course's hint notebook cannot show, because its 4-chunk corpus pins every
configuration at Recall@5 = 1.00 and Precision@5 = 0.25.

**The hybrid does not beat vector-only on this corpus, and that is the honest result.**
It ties on recall (0.846) and loses on precision (0.369 against 0.431). Shifting weight
towards the vector side recovers some precision but never exceeds the vector alone.

The reason is visible in the per-question data: **there is no question in the golden set
where BM25 succeeds and the vector retriever fails.** `multilingual-e5-small` handles the
acronyms and error codes as well as BM25 does, because tokens like `ERR-4012`, `VPN-CORP`
and `X-Atlas-Key` appear verbatim in the text and survive subword tokenisation. Queries
consisting of nothing but a bare identifier (`ERR-6003`, `bastion-nl`, `ONB-01`,
`X-Billing-Key`) were tested too, and the vector retriever finds all of them.

BM25 therefore contributes no unique recall, and on paraphrase questions it contributes
confident wrong answers that outrank correct vector hits under rank fusion. That is RRF
working exactly as designed — it fuses positions and BM25 is certain about the wrong
documents — not a defect in the implementation.

The general lesson is the one worth taking from this exercise: a modern multilingual
embedding model narrows the gap that hybrid search was invented to close. Hybrid
retrieval earns its cost when the lexical side can find something the dense side cannot,
and on a 22-document Spanish corpus with in-vocabulary identifiers, it cannot. It would
be expected to pay off on a corpus with out-of-vocabulary product codes, heavy
domain jargon, many near-duplicate documents, or a weaker or monolingual embedding model.

The default weights stay at 0.5 / 0.5 as specified. The sweep above documents that
0.3 / 0.7 measures better on this corpus, and `--weights 0.3 0.7` selects it.

## Fusion: why RRF and not a sum

`EnsembleRetriever` implements **weighted Reciprocal Rank Fusion**: each document scores
`sum(weight / (60 + rank))` across the retrievers that returned it. It uses only
*positions*, so it needs no score normalisation, and a document ranked decently by both
retrievers beats one ranked first by only one.

**Raw BM25 and cosine scores are never added anywhere in this repository.** They do not
share a scale — BM25 is unbounded and corpus-dependent, cosine lives in [-1, 1] — so a
direct sum lets whichever is numerically larger dominate. This is the error the course
materials warn about three separate times.

Fusion keys on `id_key="chunk_id"` rather than on `page_content`, so the same chunk
returned by both retrievers collapses into one fused score instead of competing with
itself.

### Spanish-aware BM25

`BM25Retriever`'s default preprocessing is `text.split()`: no lower-casing, no
punctuation stripping, no accent folding. For Spanish that means `Vacaciones` does not
match `vacaciones`, `contraseñas?` does not match `contraseñas`, and `política` does not
match `politica`. `tokenize_es` lower-cases, applies NFKD, drops combining marks and
extracts `\w+` tokens. Acronyms survive as lower case (`2FA` → `2fa`) and still match,
because queries get the same treatment.

## Tests

```bash
pytest                  # 75 tests, no API key, no network
pytest -m integration   # 6 more, needs PINECONE_API_KEY
```

| File | Covers |
|---|---|
| `test_metrics.py` | Hit, miss, results beyond k, and that precision divides by k |
| `test_chunking.py` | ≥30 chunks, token ceiling, deterministic ids, metadata validity |
| `test_schemas.py` | `extra="forbid"`, golden set parses, every expected doc exists |
| `test_config.py` | Registry dimensions, index name per provider, every validator |
| `test_index_setup.py` | Creation args, dimension/metric mismatch, readiness polling |
| `test_retriever.py` | `tokenize_es`, exactly 5 unique results, RRF promotes agreement |
| `test_integration.py` | Real index: double ingest leaves the count unchanged |

Pinecone is faked by a hand-written `FakePinecone` in `tests/conftest.py`, and the
vector retriever by a `StaticRetriever(BaseRetriever)` — both injected through
constructor parameters rather than monkeypatched. A `MagicMock` would accept any call
and hide an SDK signature change; a fake that has to spell out the shape fails loudly.

## Layout

```
pre-entrega-4/
├── CLAUDE.md               conventions for AI-assisted sessions
├── config.yaml             every tunable, validated into AppSettings
├── .env.example            PINECONE_API_KEY / OPENAI_API_KEY / INDEX_NAME / ...
├── requirements.txt        exact pins, dated
├── data/
│   ├── docs/               22 Spanish Markdown documents
│   └── golden_set.json     13 benchmark questions
├── src/cloud_rag/
│   ├── config.py           provider registry, AppSettings, .env overrides
│   ├── schemas.py          ChunkMetadata, RetrievedChunk, GoldenCase, reports
│   ├── embeddings.py       build_embeddings(), the model-window check
│   ├── index_setup.py      ensure_index(), IndexConfigurationError
│   ├── ingest.py           load, clean, split (single path), batched upsert
│   ├── retriever.py        tokenize_es, BM25 + Pinecone, RAGSystem
│   └── evaluate.py         metrics, evaluate(), console report
└── tests/
```

Tunables live in `config.yaml`, validated by `config.py`. Secrets live only in `.env`,
which is git-ignored. `INDEX_NAME`, `NAMESPACE` and `EMBEDDING_PROVIDER` may also be set
in the environment, which wins over the YAML — the brief requires `INDEX_NAME` in
`.env`.

## Course mapping

| Rubric band | Where |
|---|---|
| Cloud configuration and infrastructure (15%) | `index_setup.py`, `.env`, this section |
| Ingest pipeline and metadata (25%) | `ingest.py`, `schemas.ChunkMetadata` |
| Hybrid retriever (35%) | `retriever.RAGSystem` over `EnsembleRetriever` |
| Quantitative evaluation (25%) | `evaluate.py` |

The data and the questions are in Spanish by design: the retrieval quality being
measured is Spanish-language retrieval, which is also why the default embedding model is
multilingual rather than the course notebook's English-trained one.
