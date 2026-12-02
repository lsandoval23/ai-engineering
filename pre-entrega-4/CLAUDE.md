# Project conventions

## Language
- All code is in English: identifiers, comments, docstrings, log messages, tests, commit messages, README.
- Spanish is used only for end-user content: the documents in `data/docs/`, the golden-set questions,
  and category values derived from Spanish document names. Do not translate those.
- Do not copy Spanish identifiers from the course notebook; use the names defined in the spec.
- Graded names are kept exactly: `RAGSystem`, `evaluate.py`, `EnsembleRetriever`, `BM25Retriever`,
  and the report labels `Recall@5` / `Precision@5`.

## Layout
- Source code lives in `src/cloud_rag/`; tests in `tests/`; data in `data/`.
- No code at the repository root. Configuration files only.
- Run: `python -m cloud_rag.index_setup`, `python -m cloud_rag.ingest`, `python -m cloud_rag.evaluate`, `pytest`.

## Style
- Python 3.12. `snake_case` functions/variables, `PascalCase` classes, `UPPER_SNAKE_CASE` constants.
- Type hints on every public function. One-line module docstring per file. Pydantic v2.
- No wildcard imports, no bare `except`. f-strings.

## Retrieval rules (graded)
- The index dimension and metric come from the selected embedding provider in `config.py`;
  `ensure_index()` fails fast on a mismatch with an existing index.
- One chunking function feeds both Pinecone ingest and the BM25 retriever.
- Chunk metadata is built only through `ChunkMetadata` and always includes the full chunk `text`.
- Vector ids are deterministic (`source::chunk_index`); re-running ingest must not add vectors.
- Upserts are batched (`batch_size`) and always target the namespace.
- Hybrid fusion is `EnsembleRetriever` (weighted RRF). Never add raw BM25 and vector scores.
- Metrics divide Precision@k by k; relevance is document-level (chunk `source` == expected id).

## Configuration
- Tunables live in `config.yaml`, validated into `AppSettings` by `config.py`. Nothing in `src/`
  hardcodes a tunable, and no model name or dimension is written twice: `EMBEDDING_MODELS` in
  `config.py` is the single registry mapping a provider to its model, dimension and input window.
- `INDEX_NAME`, `NAMESPACE` and `EMBEDDING_PROVIDER` may be overridden from the environment,
  because the course brief requires `INDEX_NAME` in `.env`. The environment wins over the YAML.
- The real index name is `f"{index_name}-{embedding_provider}"`. Two providers never share an
  index: their vectors are not comparable even when the dimensions match.

## Secrets and artefacts
- API keys only through `.env` (python-dotenv). Never commit `.env`.
- Keep `.env.example` current with empty values.
- Model names, index settings and paths live in `config.yaml` / `config.py` only.
