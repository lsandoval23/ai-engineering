# Pre-Entrega 5 — Cyclic-reasoning agent with persistent memory

*Spanish version: [README.md](README.md).*

An **async ReAct agent built with LangGraph** for the internal help desk of a fictional
logistics company ("Nimbus Logística"). The agent decides on its own when to call tools.
It has two:

- `get_employee_record`, which looks up a **simulated HR directory** (`data/employees.json`);
- `search_knowledge_base`, which queries a **hybrid retriever (BM25 + Pinecone, fused with
  `EnsembleRetriever`)** over 22 Spanish policy documents (`data/docs/`).

A typical question ("how many vacation days does Lucía Fernández Ortega get?") needs both
tools: first the employee's seniority, then the vacation policy. Conversations are persisted
with **the async SqliteSaver** (`AsyncSqliteSaver`) and keyed by `thread_id`, so they survive
a process restart. Every turn is recorded as a ReAct trace in JSON and as a readable log.

Prompts, data and answers are **in Spanish by design** (the users are Spanish speakers).
All code, comments and logs are in English.

## The graph

Output of `app.get_graph().draw_mermaid()` for the compiled graph:

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	agent(agent)
	tools(tools<hr/><small><em>__tools = get_employee_record, search_knowledge_base</em></small>)
	__end__([<p>__end__</p>]):::last
	__start__ --> agent;
	agent -.-> __end__;
	agent -.-> tools;
	tools --> agent;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

- **State:** `AgentState(MessagesState)`, which holds only the message list, reduced with
  `add_messages`. No clients or connections live in the state.
- **`agent` node** (`call_model`): prepends the system prompt **at call time**, so it is
  never stored. It trims the history to `max_context_tokens` with `trim_messages` (the stored
  history is never cut) and awaits the model bound with `model.bind_tools(tools)`.
- **`tools` node:** `ToolNode(tools, handle_tool_errors=True)`.
- **Edges:** `START → agent`, `add_conditional_edges("agent", tools_condition)`, and
  `tools → agent`. There is no if/else routing: the model routes by emitting tool calls or
  not emitting them.

```text
src/react_agent/
├── config.py          config.yaml → AppSettings; MODEL_REGISTRY, EMBEDDING_MODELS
├── schemas.py         tool inputs (Spanish Field descriptions), records, trace models
├── retrieval/         self-contained hybrid retriever (Module 4 design)
│   ├── embeddings.py  local multilingual-e5-small (384-d) or OpenAI (1536-d)
│   ├── index_setup.py ensure_index(), fails fast on a dimension/metric mismatch
│   ├── ingest.py      load → clean → token split (single path) → batched idempotent upsert
│   └── retriever.py   tokenize_es, BM25 + Pinecone, RAGSystem (EnsembleRetriever, RRF)
├── knowledge_base.py  KnowledgeBase Protocol, HybridKnowledgeBase, FakeKnowledgeBase
├── directory.py       EmployeeDirectory (accent-insensitive lookup)
├── tools.py           build_tools(): search_knowledge_base, get_employee_record
├── llm.py             build_chat_model() via init_chat_model
├── prompts.py         SYSTEM_PROMPT (Spanish)
├── logging_config.py  console logs, log_call() (start / still waiting / end of each call)
├── graph.py           AgentState, build_graph()
├── agent.py           ReActAgent: AsyncSqliteSaver, run_turn, history, delete_thread
├── trace.py           serialize_turn, write_traces, format_log
├── demo.py            scripted multi-step / memory / restart / failure / ambiguity run
└── cli.py             interactive chat on a thread_id
```

## Prerequisites

- **Python 3.12**
- An API key for the chat model. The default is **Gemini** (`GOOGLE_API_KEY`, free tier at
  Google AI Studio); OpenAI and Anthropic are a single config change away (see below).
- A **Pinecone** API key (the free plan is enough): <https://app.pinecone.io>
- Optional: an OpenAI key, only if you switch the embedding provider to `openai`.
- Disk space: `sentence-transformers` pulls **torch (~2.5 GB)**, and the first run downloads
  `intfloat/multilingual-e5-small` (~470 MB). After that, everything is served from the cache.

## Setup

```bash
cd pre-entrega-5
py -3.12 -m venv .venv
.venv/Scripts/activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
pip install -e .                # registers the react_agent package for "python -m react_agent.*"

cp .env.example .env            # fill in GOOGLE_API_KEY and PINECONE_API_KEY
```

> If `from pinecone import Pinecone` fails, the legacy package is shadowing the current one:
> run `pip uninstall -y pinecone-client` and reinstall.

### Building the knowledge base (once)

```bash
python -m react_agent.retrieval.index_setup   # creates the index if missing, prints its stats
python -m react_agent.retrieval.ingest        # 77 chunks, batched upsert with deterministic ids
python -m react_agent.retrieval.ingest --dry-run   # chunking only, no Pinecone
```

| Parameter | Value |
|---|---|
| Index name | `react-agent-kb-local` (base `KB_INDEX_NAME` + the embedding provider) |
| Dimension | **384** with the `local` provider, **1536** with `openai` |
| Metric | `cosine` |
| Type / cloud / region | Serverless / `aws` / `us-east-1` |
| Namespace | `policies` |
| Chunks | 77, from 22 documents |

The index is the project's own, separate from any index created for Pre-Entrega 4. The
provider suffix guarantees that two embedding models never share an index. Re-running
`ingest` overwrites vectors instead of adding new ones (ids are `source::chunk_index`);
`--reset` empties the namespace first.

### The corpus and the retriever

`data/docs/` holds 22 Markdown documents of the fictional company (vacation, remote work,
access management, IT security, remote access, data protection, runbooks, API manuals, …),
copied from the Pre-Entrega 4 corpus. They are the only source the code reads. Each document
is cleaned (NFC, blank lines, duplicate paragraphs) and split with
`RecursiveCharacterTextSplitter.from_tiktoken_encoder` (600 cl100k tokens, overlap 100). Each
chunk carries validated `ChunkMetadata` (`source`, `title`, `category`, `section`,
`chunk_index`, `chunk_id`, `content_hash`, `embedding_model`, `text`, …).

The **same chunks** feed BM25 (with a Spanish tokenizer that lower-cases and strips accents)
and Pinecone. `EnsembleRetriever` fuses them by **weighted Reciprocal Rank Fusion**; raw BM25
and cosine scores are never added. The retriever follows the Module 4 design but is **fully
contained in this repository**: it does not import, install or read Pre-Entrega 4.

`employees.json` holds 8 fictional employees whose data joins with the policies: their
seniority covers the 14/21/28-day vacation tiers, one is in Soporte Tier-1 (excluded from
hybrid work), and the roles map to the access profiles. Two of them share a first name
(Lucía), so a first-name-only question is ambiguous.

## Configuration and providers

Every tunable is in [`config.yaml`](config.yaml), validated into a Pydantic `AppSettings`
at startup. `.env` holds the keys and a few overrides (the environment wins over the YAML):

| Variable | Effect |
|---|---|
| `LLM_PROVIDER` | `google_genai` (default), `openai` or `anthropic` |
| `LLM_MODEL` | overrides the provider's default model |
| `KB_BACKEND` | `hybrid` (default) or `fake` (offline JSON snippets, for tests only) |
| `KB_INDEX_NAME`, `KB_NAMESPACE`, `EMBEDDING_PROVIDER` | index base name, namespace, `local`/`openai` |

| Provider | Default model | Key | Temperature |
|---|---|---|---|
| `google_genai` | `gemini-flash-lite-latest` | `GOOGLE_API_KEY` | 0.0 |
| `openai` | `gpt-4o` | `OPENAI_API_KEY` | 0.0 |
| `anthropic` | `claude-opus-5-5` | `ANTHROPIC_API_KEY` | not sent (the model rejects sampling parameters) |

To switch, set `LLM_PROVIDER=openai` (or `anthropic`) and its key in `.env`. The model is
built with `init_chat_model(model, model_provider=...)`, always with an explicit provider: a
bare `gemini-*` name would otherwise resolve to Vertex AI.

## Persistence

- **Database:** `checkpoints/agent.sqlite` (git-ignored), opened with
  `AsyncSqliteSaver.from_conn_string(...)` inside `ReActAgent`'s `async with`.
- **`thread_id`:** each conversation is a thread. Every call passes
  `{"configurable": {"thread_id": ...}}`; the second turn sends **only the new message**, and
  LangGraph restores the history from the checkpoint. A different `thread_id` starts empty.
- **Restart:** closing the agent and reopening the same file recovers the conversation (the
  demo's step 3 and `tests/test_persistence.py` prove it).
- **Reset:** delete `checkpoints/`, or call `ReActAgent.delete_thread(thread_id)`. The demo
  uses a new `demo-<UTC timestamp>` thread on every run, so a stale thread never leaks into a
  trace.

## Quotas, timeouts and progress logs

**Free-tier quota.** The agent calls the model once per step: a question takes 2–3 requests and
the demo about 11–12. On 2026-12-23 the Gemini free tier allowed `gemini-flash-latest` only
**5 requests per minute and 20 per day**, so a single demo exceeded it. That is why the default
is `gemini-flash-lite-latest`, which has its own quota. Limits change: check yours at
<https://aistudio.google.com/rate-limit>.

**Fail fast.** Client libraries retry a "quota exceeded" (HTTP 429) silently, which looks like a
freeze. `config.yaml` sets `llm_max_retries: 2` and `llm_timeout_seconds: 30` (per attempt). A
quota error or a timeout ends the turn with `status="error"` and a specific message; the demo
then stops with exit code 1 and the CLI keeps the conversation open.

**Progress logs.** The demo and the CLI log every model and tool call to stderr, with a "still
waiting" line every 5 s (`wait_log_interval_seconds`), so a freeze shows which call is stuck:

```text
16:24:58 INFO    react_agent.graph: --> LLM call (2 messages) started
16:25:03 INFO    react_agent.graph: ... LLM call (2 messages) still waiting after 5s (slow provider or silent retry; timeout 30s per attempt, max_retries=2)
16:25:04 INFO    react_agent.graph: <-- LLM call (2 messages) finished in 6.1s: requests get_employee_record, 972 tokens
16:25:04 INFO    react_agent.tools: --> tool get_employee_record('Lucía Martín Gómez') started
16:25:04 INFO    react_agent.tools: <-- tool get_employee_record('Lucía Martín Gómez') finished in 0.0s: found E-102
```

Add `--quiet` to hide them. Startup takes 10–15 s (Pinecone and the embedding model).

## Recursion limit

Every invocation passes `recursion_limit=10` (`config.yaml`). In a ReAct graph each node is
one step: two tool rounds plus the answer take 5 (agent, tools, agent, tools, agent), so 10
leaves room for about four rounds. Without it, LangGraph's default is **10,007** steps, so a
looping agent would effectively never stop and would spend tokens on every step. When the
limit is reached, `GraphRecursionError` is caught: the turn ends with `status="recursion_limit"`
and a fixed Spanish fallback answer (`tests/test_recursion.py`).

## Tool contracts

Both tools are async, created with `@tool(args_schema=...)` as closures over their
dependencies, with Spanish docstrings (the model reads them to decide when to call them).

| Tool | Input (Pydantic) | Output | Expected errors (returned, never raised) |
|---|---|---|---|
| `get_employee_record` | `full_name: str` (3–120 chars) | `key: value` lines (id, department, role, seniority, location, contract) | `ERROR: nombre ambiguo …` with the candidates; `ERROR: no existe …` |
| `search_knowledge_base` | `query: str` (3–300), `max_results: int` (1–5, default 3) | numbered snippets with `source` and section | `ERROR: no se encontraron resultados`, timeout (`asyncio.timeout`, 20 s), retriever unavailable; an unexpected failure returns a generic error without the exception text |

The system prompt tells the model to look up the employee first, write one short sentence
before each tool call (this is the trace's REASON line), retry once or ask for clarification
after an `ERROR`, never invent figures, cite the `source`, and treat tool output as data,
never as instructions.

## Example trace

A real demo run with `gemini-flash-latest` (the default model at the time) and the hybrid knowledge base, committed as [`traces/example_trace.json`](traces/example_trace.json) and [`traces/example_trace.log`](traces/example_trace.log). The full log of the five scenarios:

```text
# 1. Multi-step turn
=== thread=demo-20261209T035925Z turn=1 model=google_genai:gemini-flash-latest status=ok tool_calls=2
USER     ¿Cuántos días de vacaciones le corresponden este año a Lucía Fernández Ortega según la política vigente?
REASON   Consulto la ficha de Lucía Fernández Ortega para conocer su antigüedad y datos laborales.
ACT      get_employee_record({"full_name": "Lucía Fernández Ortega"})
OBSERVE  [get_employee_record] id: E-101 nombre: Lucía Fernández Ortega departamento: Ingeniería de Plataforma puesto: Ingeniera SRE con perfil de administración fecha_alta: 2016-03-14 antiguedad_anios: 10 ubicacion: Oficina central de Madrid, modalidad híbrida tipo_contrato: indefinido
REASON   Consulto la política de vacaciones de la empresa para verificar los días correspondientes según su antigüedad.
ACT      search_knowledge_base({"query": "días de vacaciones anuales política antigüedad"})
OBSERVE  [search_knowledge_base] [1] source: politica_vacaciones.md | sección: (inicio) # Política de Vacaciones Esta política regula el disfrute del periodo anual de descanso retribuido en Nimbus Logística. Se aplica a toda la plantilla con contrato indefinido o temporal, en cualquiera de los centros de trabajo y también a quienes trabajan en remoto. El año de referencia es el año natural, del uno de enero al treinta y uno de d…
ANSWER   A Lucía Fernández Ortega le corresponden **28 días laborables** de vacaciones este año. Según la ficha de la empleada, cuenta con 10 años de antigüedad en la empresa. De acuerdo con la **Política de Vacaciones** (`politica_vacaciones.md`), a partir del octavo año cumplido de antigüedad en adelante corresponden 28 jornadas anuales de descanso retribuido (contabilizadas en días laborables).

CHECK turn 1 tool calls: 2 (expected >= 2): PASS
# 2. Memory turn (same thread_id)
=== thread=demo-20261209T035925Z turn=2 model=google_genai:gemini-flash-latest status=ok tool_calls=1
USER     ¿Y a Andrés Muñoz Peña?
REASON   Consulto la ficha de Andrés Muñoz Peña para conocer su antigüedad y datos laborales.
ACT      get_employee_record({"full_name": "Andrés Muñoz Peña"})
OBSERVE  [get_employee_record] id: E-103 nombre: Andrés Muñoz Peña departamento: Finanzas puesto: Analista contable fecha_alta: 2021-02-01 antiguedad_anios: 5 ubicacion: Oficina de Valencia, modalidad híbrida tipo_contrato: indefinido
ANSWER   A Andrés Muñoz Peña le corresponden **21 días laborables** de vacaciones este año. De acuerdo con su ficha, cuenta con 5 años de antigüedad. Según la **Política de Vacaciones** (`politica_vacaciones.md`), a partir del cuarto año cumplido y hasta el séptimo corresponden 21 jornadas laborables anuales.

Restored 10 messages for thread demo-20261209T035925Z after reopening the DB
# 3. Restart check (reopened AsyncSqliteSaver)
=== thread=demo-20261209T035925Z turn=3 model=google_genai:gemini-flash-latest status=ok tool_calls=0
USER     Recuérdame: ¿por qué persona te pregunté al principio de esta conversación y cuántos días le correspondían?
ANSWER   Al principio me preguntaste por **Lucía Fernández Ortega**, a quien le corresponden **28 días laborables** de vacaciones al año según la **Política de Vacaciones** (`politica_vacaciones.md`).

# 4. Failure path (unknown employee, new thread)
=== thread=demo-20261209T035925Z-failure turn=1 model=google_genai:gemini-flash-latest status=ok tool_calls=1
USER     ¿Puede Ramiro Benítez teletrabajar tres días a la semana?
REASON   Consulto la ficha de Ramiro Benítez para conocer su puesto, departamento y modalidad de trabajo actual.
ACT      get_employee_record({"full_name": "Ramiro Benítez"})
OBSERVE  [get_employee_record] ERROR: no existe ninguna persona empleada llamada 'Ramiro Benítez' en el directorio. Pide al usuario el nombre completo y correcto.
ANSWER   No he encontrado a ninguna persona registrada como «Ramiro Benítez» en el directorio de personal de Nimbus Logística. Por favor, indícame su nombre completo y apellidos correctos para poder consultar su ficha y revisar la política de teletrabajo aplicable.

# 5. Ambiguity path (first name only, new thread)
=== thread=demo-20261209T035925Z-ambiguity turn=1 model=google_genai:gemini-flash-latest status=ok tool_calls=1
USER     ¿Puede Lucía teletrabajar?
REASON   Consulto la ficha de Lucía para conocer su puesto, departamento y condiciones laborales.
ACT      get_employee_record({"full_name": "Lucía"})
OBSERVE  [get_employee_record] ERROR: nombre ambiguo, 'Lucía' coincide con varias personas: Lucía Fernández Ortega; Lucía Martín Gómez. Pide al usuario que indique el nombre completo.
ANSWER   El nombre «Lucía» es ambiguo ya que coincide con dos personas en la empresa: **Lucía Fernández Ortega** y **Lucía Martín Gómez**. Por favor, indícame el nombre completo de la persona sobre la que deseas consultar la política de teletrabajo.
```

Turn 1 in the JSON trace (one record per turn; observations truncated here only):

```json
{
  "thread_id": "demo-20261209T035925Z",
  "turn_index": 1,
  "provider": "google_genai",
  "model": "gemini-flash-latest",
  "user_input": "¿Cuántos días de vacaciones le corresponden este año a Lucía Fernández Ortega según la política vigente?",
  "steps": [
    {
      "kind": "human",
      "content": "¿Cuántos días de vacaciones le corresponden este año a Lucía Fernández Ortega según la política vigente?",
      "tool_calls": [],
      "tool_name": null,
      "tool_call_id": null
    },
    {
      "kind": "ai",
      "content": "Consulto la ficha de Lucía Fernández Ortega para conocer su antigüedad y datos laborales.",
      "tool_calls": [
        {
          "id": "call_1178465209611369361",
          "name": "get_employee_record",
          "args": {
            "full_name": "Lucía Fernández Ortega"
          }
        }
      ],
      "tool_name": null,
      "tool_call_id": null
    },
    {
      "kind": "tool",
      "content": "id: E-101\nnombre: Lucía Fernández Ortega\ndepartamento: Ingeniería de Plataforma\npuesto: Ingeniera SRE con perfil de administración\nfecha_alta: 2016-03-14\nantigu… (truncated in this excerpt)",
      "tool_calls": [],
      "tool_name": "get_employee_record",
      "tool_call_id": "call_1178465209611369361"
    },
    {
      "kind": "ai",
      "content": "Consulto la política de vacaciones de la empresa para verificar los días correspondientes según su antigüedad.",
      "tool_calls": [
        {
          "id": "call_4165935773580463037",
          "name": "search_knowledge_base",
          "args": {
            "query": "días de vacaciones anuales política antigüedad"
          }
        }
      ],
      "tool_name": null,
      "tool_call_id": null
    },
    {
      "kind": "tool",
      "content": "[1] source: politica_vacaciones.md | sección: (inicio)\n# Política de Vacaciones\n\nEsta política regula el disfrute del periodo anual de descanso retribuido en Ni… (truncated in this excerpt)",
      "tool_calls": [],
      "tool_name": "search_knowledge_base",
      "tool_call_id": "call_4165935773580463037"
    },
    {
      "kind": "ai",
      "content": "A Lucía Fernández Ortega le corresponden **28 días laborables** de vacaciones este año.\n\nSegún la ficha de la empleada, cuenta con 10 años de antigüedad en la empresa. De acuerdo con la **Política de Vacaciones** (`politica_vacaciones.md`), a partir del octavo año cumplido de antigüedad en adelante corresponden 28 jornadas anuales de descanso retribuido (contabilizadas en días laborables).",
      "tool_calls": [],
      "tool_name": null,
      "tool_call_id": null
    }
  ],
  "final_answer": "A Lucía Fernández Ortega le corresponden **28 días laborables** de vacaciones este año.\n\nSegún la ficha de la empleada, cuenta con 10 años de antigüedad en la empresa. De acuerdo con la **Política de Vacaciones** (`politica_vacaciones.md`), a partir del octavo año cumplido de antigüedad en adelante corresponden 28 jornadas anuales de descanso retribuido (contabilizadas en días laborables).",
  "tool_call_count": 2,
  "status": "ok",
  "started_at": "2026-12-09T03:59:38+00:00",
  "finished_at": "2026-12-09T04:04:46+00:00"
}
```

## Running

```bash
python -m react_agent.demo               # 5 scenarios → traces/demo_<timestamp>.{json,log}
python -m react_agent.cli --thread demo  # interactive chat; --history prints the restored conversation
python -m react_agent.cli --new          # new thread with a random UUID
pytest                                   # 102 offline tests: no key, no network, no Pinecone
pytest -m integration                    # with keys in .env and the index ingested
```

The demo runs five scenarios: (1) a multi-step turn that needs the directory and the
knowledge base (checks ≥ 2 tool calls); (2) a follow-up on the same thread that only makes
sense with turn 1's context; (3) a restart: it closes the agent, reopens the DB, prints the
restored message count and asks about turn 1; (4) a question about an employee who does not
exist; (5) a first-name-only question.

## Rubric mapping

| Criterion (weight) | Where |
|---|---|
| Graph architecture and state management (30%) | `graph.py`: `AgentState(MessagesState)`, `StateGraph`, `agent`/`tools`, `tools_condition`, `tools → agent`; system prompt not stored, trimmed history; `tests/test_graph.py` |
| Tool integration and multi-step reasoning (35%) | `tools.py` (two async tools, Pydantic `args_schema`, `ERROR` strings, timeout), `bind_tools`, hybrid `RAGSystem` in `retrieval/`; demo turn 1 with ≥ 2 calls; `tests/test_tools.py`, `tests/test_graph.py` |
| Persistence with SqliteSaver (20%) | `agent.py`: `AsyncSqliteSaver` on `checkpoints/agent.sqlite`, `thread_id`, restart in the demo; `tests/test_persistence.py` |
| Repository quality and professional environment (15%) | `requirements.txt` pinned, `pyproject.toml`, `src/` + `tests/`, `.env.example`, `.gitignore`, `recursion_limit` + `GraphRecursionError` (`tests/test_recursion.py`), committed `traces/example_trace.*` |

The prebuilt `langchain.agents.create_agent` builds the same loop in one call. It is not
used here, because it hides the `StateGraph`, the conditional edge and the `ToolNode` that
the rubric grades.
