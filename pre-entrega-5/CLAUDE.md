# Project conventions

## Language
- All code is in English: identifiers, comments, non-tool docstrings, log messages, tests, commit messages, README.en.md.
- Spanish is used only for text that reaches the model or the end user: the system prompt, tool docstrings,
  Pydantic Field descriptions of tool inputs, tool error strings, fallback answers, `data/` files, and
  demo/test questions. Do not translate those. `README.md` is the Spanish version of `README.en.md`.
- Do not copy Spanish identifiers from the course notebook; use the names defined in the spec.
- Graded names are kept exactly: `StateGraph`, `MessagesState`, `ToolNode`, `tools_condition`, `bind_tools`,
  `AsyncSqliteSaver`, `recursion_limit`, `thread_id`. Graph nodes are named `agent` and `tools`.

## Layout
- Source code lives in `src/react_agent/`; tests in `tests/`; data in `data/`; traces in `traces/`.
- `docs/` holds the architecture guide: `architecture.md` (Spanish) and `architecture.en.md` (English), kept in sync.
- No code at the repository root. Configuration files only.
- The project is self-contained: the hybrid retriever lives in `src/react_agent/retrieval/` and its corpus in `data/docs/`.
  Never import, install or modify another course repository (e.g. Pre-Entrega 4).
- Run: `python -m react_agent.retrieval.index_setup`, `python -m react_agent.retrieval.ingest`,
  `python -m react_agent.demo`, `python -m react_agent.cli --thread <id>`, `pytest`.

## Style
- Python 3.12, asyncio throughout. `snake_case` functions/variables, `PascalCase` classes, `UPPER_SNAKE_CASE` constants.
- Type hints on every public function. One-line module docstring per file. Pydantic v2.
- No wildcard imports, no bare `except`. f-strings.

## Configuration
- Tunables live in `config.yaml`, validated into `AppSettings` by `config.py`. Nothing in `src/` hardcodes a
  tunable. The registries `MODEL_REGISTRY` (chat models) and `EMBEDDING_MODELS` (embeddings) in `config.py` are
  the only place a model name or a dimension is written.
- `LLM_PROVIDER`, `LLM_MODEL`, `KB_BACKEND`, `KB_INDEX_NAME`, `KB_NAMESPACE` and `EMBEDDING_PROVIDER` may be
  overridden from the environment; the environment wins over the YAML.
- The real index name is `f"{index_name}-{embedding_provider}"`: two embedding providers never share an index.

## Retrieval rules
- One chunking function feeds both Pinecone ingest and the BM25 retriever.
- Chunk metadata is built only through `ChunkMetadata` and always includes the full chunk `text`.
- Vector ids are deterministic (`source::chunk_index`); re-running ingest must not add vectors,
  and it deletes the vectors whose chunk no longer exists.
- Only `index_setup` and `ingest` may create the index; queries use `open_populated_index()`, which fails if it is empty.
- Upserts are batched (`batch_size`) and always target the namespace of the resolved index; the index dimension and
  metric come from the selected embedding provider, and `ensure_index()` fails fast on a mismatch.
- Hybrid fusion is `EnsembleRetriever` (weighted RRF). Never add raw BM25 and vector scores.
- `RAGSystem` is synchronous; tools call it through `asyncio.to_thread`.

## Agent rules (graded)
- Routing to tools is only `tools_condition`; never add if/else routing on message content.
- Every tool has a Pydantic `args_schema` with bounded fields and a specific Spanish docstring.
- Tools return `ERROR: ...` strings for expected failures (not found, ambiguous, empty, timeout); they never raise for those.
- Tools receive their dependencies by closure; no clients or connections in the graph state.
- Every invocation passes `thread_id` and `recursion_limit` from the settings; `GraphRecursionError` is caught.
- A stored tool call must always have its `ToolMessage`: `run_turn` repairs interrupted turns before adding a question.
- The system prompt is prepended at call time and never stored in the state; history is trimmed before each model call.
- Persistence is `AsyncSqliteSaver` on `checkpoint_db_path`; demos use a fresh thread id per run.
- `init_chat_model` is always called with an explicit `model_provider`.

## Secrets and artefacts
- API keys only through `.env` (python-dotenv). Never commit `.env`, `checkpoints/` or uncurated traces.
- Keep `.env.example` current with empty values.
- Model names, limits and paths live in `config.yaml` / `config.py` only.
