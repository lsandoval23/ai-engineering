# Architecture guide

*Spanish version: [architecture.md](architecture.md). Setup and usage: [README.en.md](../README.en.md).*

How the classes and functions of `react_agent` relate, and what happens in each main flow.

## 1. The project in one minute

A user asks a question in Spanish. A language model decides whether it needs data and, if so,
which of two tools to call: the employee directory or the policy search. It reads the result and
decides again, until it can answer. That cycle is the **ReAct loop**. The conversation is saved in
SQLite under a `thread_id`, so it can be resumed later.

There are two separate stages:

- **Preparation, run once:** `index_setup` and `ingest` upload the policies to Pinecone.
- **Use, run many times:** `demo` and `cli` start the agent and ask it questions.

Suggested reading order for the code:

1. [`graph.py`](../src/react_agent/graph.py): the loop itself, in `build_graph`.
2. [`agent.py`](../src/react_agent/agent.py): `ReActAgent.run_turn`, which runs the loop for one question.
3. [`tools.py`](../src/react_agent/tools.py): what the model can call.
4. [`knowledge_base.py`](../src/react_agent/knowledge_base.py) and
   [`retriever.py`](../src/react_agent/retrieval/retriever.py): how policies are searched.
5. [`demo.py`](../src/react_agent/demo.py): `build_runtime`, where all the pieces are put together.

## 2. Layers and modules

Arrows mean "uses". Almost all point down; the two that go up from `retriever.py` are functions it
shares with the preparation commands.

```mermaid
flowchart TB
    subgraph entry["Entry points"]
        cli["cli.py"]
        demo["demo.py"]
        ingest_cmd["retrieval/ingest.py"]
        setup["retrieval/index_setup.py"]
    end
    subgraph core["Agent core"]
        agent["agent.py<br/>ReActAgent"]
        graph_mod["graph.py<br/>build_graph"]
        trace["trace.py"]
        llm["llm.py<br/>build_chat_model"]
    end
    subgraph access["Tools and data access"]
        tools["tools.py<br/>build_tools"]
        kb["knowledge_base.py"]
        directory["directory.py"]
        retriever["retrieval/retriever.py<br/>RAGSystem"]
        embeddings["retrieval/embeddings.py"]
    end
    subgraph external["External systems and files"]
        sqlite[("SQLite<br/>checkpoints")]
        provider["LLM provider"]
        docs[("data/docs")]
        pinecone[("Pinecone")]
        employees[("employees.json")]
    end

    cli -->|"build_runtime"| demo
    cli --> agent
    demo --> agent
    demo --> llm
    demo --> tools
    agent --> graph_mod
    agent --> trace
    agent --> sqlite
    llm --> provider
    tools --> kb
    tools --> directory
    directory --> employees
    kb --> retriever
    retriever --> embeddings
    retriever -->|"load_chunks"| ingest_cmd
    retriever -->|"open_populated_index"| setup
    ingest_cmd --> embeddings
    ingest_cmd -->|"ensure_index"| setup
    ingest_cmd --> docs
    setup --> pinecone
```

Left out to keep the diagram readable:

- `config.py` (`get_settings`) is used by almost every module; it turns `config.yaml` and `.env`
  into one `AppSettings` object.
- `schemas.py` defines the data that travels between modules, and `logging_config.py` the progress logs.
- `demo.py` also builds the knowledge base and the directory that it passes to `build_tools`.
- `graph.py` does not import `tools.py` or `llm.py`: it receives the model and the tools as arguments.

`ingest.py` and `index_setup.py` have two roles: you can run them as commands, and the retriever
also imports functions from them.

## 3. Classes

There are few classes. Much of the logic lives in functions, so the diagrams come with a table of
the functions that connect them.

### 3.1 Agent side

```mermaid
classDiagram
    direction LR
    class ReActAgent {
        +Path db_path
        +str provider
        +str model_name
        +int recursion_limit
        +app CompiledStateGraph
        +run_turn(thread_id, user_input) TurnTrace
        +history(thread_id) list~BaseMessage~
        +delete_thread(thread_id)
        -_repair_interrupted_turn(thread_id)
    }
    class AgentState {
        +messages
    }
    class TurnTrace {
        +str thread_id
        +int turn_index
        +str final_answer
        +int tool_call_count
        +TurnStatus status
    }
    class TraceStep {
        +StepKind kind
        +str content
    }
    class ToolCallRecord {
        +str name
        +dict args
    }
    class KnowledgeBase {
        <<Protocol>>
        +search(query, max_results) list~KnowledgeSnippet~
    }
    class HybridKnowledgeBase
    class FakeKnowledgeBase
    class KnowledgeSnippet {
        +str source
        +str section
        +str text
        +int rank
    }
    class EmployeeDirectory {
        +from_json(path)$ EmployeeDirectory
        +lookup(full_name)
    }
    class EmployeeRecord {
        +str full_name
        +date hire_date
        +seniority_on(day) int
    }

    MessagesState <|-- AgentState
    ReActAgent --> AsyncSqliteSaver : opens and closes
    ReActAgent ..> AgentState : runs a graph over
    ReActAgent ..> TurnTrace : returns
    TurnTrace *-- TraceStep
    TraceStep *-- ToolCallRecord
    KnowledgeBase <|.. HybridKnowledgeBase
    KnowledgeBase <|.. FakeKnowledgeBase
    KnowledgeBase ..> KnowledgeSnippet : returns
    HybridKnowledgeBase --> RAGSystem : delegates to
    EmployeeDirectory o-- EmployeeRecord
```

- `MessagesState` and `AsyncSqliteSaver` come from LangGraph.
- `KnowledgeBase` is a `Protocol`: the two backends do not inherit from it, they only have a
  `search` method with the same signature.
- `ReActAgent` has no link to `KnowledgeBase` or `EmployeeDirectory`. Only the tools know them.

### 3.2 Retrieval and configuration

```mermaid
classDiagram
    direction LR
    class RAGSystem {
        +int top_k
        +tuple weights
        +BaseRetriever retriever
        +get_top_k(query) list~RetrievedChunk~
    }
    class EnsembleRetriever {
        <<LangChain>>
        +invoke(query)
    }
    class BM25Retriever {
        <<LangChain>>
    }
    class PineconeRetriever {
        <<PineconeVectorStore.as_retriever>>
    }
    class RetrievedChunk {
        +str chunk_id
        +str source
        +str section
        +str text
        +int rank
    }
    class ChunkMetadata {
        +str source
        +str chunk_id
        +str section
        +str content_hash
        +str text
    }
    class AppSettings {
        +model_spec ModelSpec
        +embedding EmbeddingModelSpec
        +llm_model str
        +resolved_index_name str
    }
    class ModelSpec {
        +str model
        +str api_key_env
        +bool accepts_temperature
    }
    class EmbeddingModelSpec {
        +str model_name
        +int dimension
        +str document_prefix
        +str query_prefix
    }

    RAGSystem *-- EnsembleRetriever
    EnsembleRetriever o-- BM25Retriever : by words
    EnsembleRetriever o-- PineconeRetriever : by meaning
    RAGSystem ..> RetrievedChunk : returns
    BM25Retriever ..> ChunkMetadata : chunks carry
    PineconeRetriever ..> ChunkMetadata : chunks carry
    RAGSystem ..> AppSettings : get_settings
    AppSettings ..> ModelSpec : MODEL_REGISTRY
    AppSettings ..> EmbeddingModelSpec : EMBEDDING_MODELS
```

`PineconeRetriever` is a label for this diagram, not a class in the code: it is the object that
`build_vector_retriever` returns.

### 3.3 The functions that connect the classes

| Function | Called by | Returns |
|---|---|---|
| `build_runtime` (`demo.py`) | `run_demo`, `chat` | the model and the list of tools |
| `build_chat_model` (`llm.py`) | `build_runtime` | the configured chat model |
| `build_knowledge_base` (`knowledge_base.py`) | `build_runtime` | `HybridKnowledgeBase` or `FakeKnowledgeBase` |
| `build_tools` (`tools.py`) | `build_runtime` | `get_employee_record` and `search_knowledge_base` |
| `build_graph` (`graph.py`) | `ReActAgent.__aenter__` | the uncompiled `StateGraph` |
| `build_window` (`graph.py`) | `call_model`, on every model call | system prompt plus the history that fits |
| `load_chunks` (`ingest.py`) | `ingest`, `RAGSystem` | the chunked documents |
| `serialize_turn` (`trace.py`) | `ReActAgent.run_turn` | the turn's `TurnTrace` |

## 4. Flow A: startup

This is the sequence for `python -m react_agent.cli` or `react_agent.demo` with the default
`hybrid` backend. Most of the startup time goes on Pinecone and the embedding model.

```mermaid
sequenceDiagram
    participant Main as cli / demo
    participant Runtime as build_runtime
    participant KB as HybridKnowledgeBase
    participant RAG as RAGSystem
    participant Agent as ReActAgent
    participant DB as SQLite

    Main->>Runtime: build_runtime()
    Runtime->>Runtime: build_chat_model()
    Runtime->>Runtime: EmployeeDirectory.from_json()
    Runtime->>KB: build_knowledge_base()
    KB->>RAG: RAGSystem()
    RAG->>RAG: load_chunks() and build_bm25_retriever()
    RAG->>RAG: open_populated_index() and build_embeddings()
    Runtime->>Runtime: build_tools(kb, directory)
    Runtime-->>Main: model, tools
    Main->>Agent: async with ReActAgent(model, tools)
    Agent->>DB: open AsyncSqliteSaver and setup()
    Agent->>Agent: build_graph(model, tools).compile(checkpointer)
    Agent-->>Main: agent ready
```

## 5. Flow B: one turn

The most important flow. The example is turn 1 of
[`example_trace.log`](../traces/example_trace.log): how many vacation days does Lucía Fernández
Ortega get? It needs both tools.

```mermaid
sequenceDiagram
    actor User
    participant Agent as ReActAgent<br/>(run_turn)
    participant Node as agent node<br/>(call_model)
    participant LLM as LLM provider
    participant Tools as tools node<br/>(ToolNode)
    participant DB as SQLite

    User->>Agent: question + thread_id
    Agent->>DB: _repair_interrupted_turn(), history()
    DB-->>Agent: previous messages
    Agent->>Node: app.ainvoke(new message, config)

    Note over Node,Tools: ReAct loop, checkpointed after each step
    Node->>LLM: build_window(): system prompt + history
    LLM-->>Node: tool call: get_employee_record
    Node->>Tools: tools_condition finds tool calls
    Tools-->>Node: ToolMessage with the employee record
    Node->>LLM: history + employee record
    LLM-->>Node: tool call: search_knowledge_base
    Node->>Tools: tools_condition finds tool calls
    Tools-->>Node: ToolMessage with policy snippets
    Node->>LLM: history + record + snippets
    LLM-->>Node: final answer, no tool calls

    Node-->>Agent: tools_condition routes to END
    Agent->>Agent: serialize_turn(new messages only)
    Agent-->>User: TurnTrace with final_answer
```

- **Who decides?** The model. `tools_condition` only checks whether its last message has tool
  calls: if so it goes to `tools`, otherwise it ends.
- **How many steps?** Each node visit counts as one, so this turn uses 5 of the 10 that
  `recursion_limit` allows.
- **What is stored?** The question, the model messages and the tool results. The system prompt is
  added on each model call and never saved.

## 6. Flow C: knowledge-base search

What happens inside one `search_knowledge_base` call. Two searches with different strengths are
combined: BM25 finds exact words and Pinecone finds similar meaning.

```mermaid
sequenceDiagram
    participant Tool as search_knowledge_base
    participant KB as HybridKnowledgeBase
    participant RAG as RAGSystem<br/>(worker thread)
    participant Ens as EnsembleRetriever
    participant BM as BM25Retriever
    participant PC as Pinecone

    Tool->>KB: search(query, max_results)
    KB->>RAG: asyncio.to_thread(get_top_k, query)
    RAG->>Ens: invoke(query)
    Ens->>BM: query, tokenised by tokenize_es
    BM-->>Ens: up to 10 candidates
    Ens->>PC: query, as an embedding
    PC-->>Ens: up to 10 candidates
    Ens->>Ens: weighted RRF, matched by chunk_id
    Ens-->>RAG: fused list
    RAG-->>KB: at most top_k RetrievedChunk
    KB-->>Tool: at most max_results KnowledgeSnippet
    Tool-->>Tool: format as numbered text with source
```

- **RRF** (Reciprocal Rank Fusion) uses positions, not scores: each search adds
  `weight / (60 + position)` to a chunk. A chunk that ranks well in both rises to the top.
- `asyncio.to_thread` is there because `RAGSystem` is synchronous and would block the event loop.
- The tool wraps the search in `asyncio.timeout`, 20 seconds by default.

## 7. Flow D: ingest

`python -m react_agent.retrieval.ingest`, run once or whenever the documents change.

```mermaid
flowchart TD
    start(["ingest()"]) --> ensure["ensure_index()<br/>create, or check dimension and metric"]
    ensure --> reset{"--reset?"}
    reset -->|yes| wipe["reset_namespace()"]
    reset -->|no| load
    wipe --> load

    subgraph shared["load_chunks()"]
        load["load_documents()<br/>read data/docs/*.md"] --> clean["clean_text()"]
        clean --> split["splitter: 600 tokens, overlap 100"]
        split --> meta["ChunkMetadata<br/>chunk_id = source::chunk_index"]
    end

    meta --> oversized["report_oversized()"]
    oversized --> upsert["upsert_chunks()<br/>embed and upload in batches"]
    upsert --> stale["delete_stale_vectors()"]
    stale --> wait["wait_until_queryable()"]
    wait --> done(["number of chunks"])

    upsert --> pinecone[("Pinecone")]
    meta -.->|"at agent startup"| bm25["build_bm25_retriever()"]
```

- The dotted arrow is the key relationship: the agent runs `load_chunks` again at startup to build
  BM25 in memory. Both searches therefore see identical chunks with the same `chunk_id`, which is
  what lets RRF match them.
- **Consequence:** if you edit `data/docs/`, run `ingest` again. Otherwise BM25 uses the new text
  and Pinecone still has the old one.
- `chunk_id` is always the same for the same file and position, so repeating the ingest overwrites
  vectors instead of duplicating them.

## 8. Flow E: memory across restarts

```mermaid
sequenceDiagram
    actor User
    participant A1 as ReActAgent<br/>(first run)
    participant DB as SQLite<br/>(agent.sqlite)
    participant A2 as ReActAgent<br/>(second run)

    User->>A1: run_turn("demo", "How many days does Lucía get?")
    A1->>DB: save checkpoints for thread "demo"
    A1-->>User: answer
    Note over A1: the program closes
    User->>A2: run_turn("demo", "And Andrés?")
    A2->>DB: load thread "demo"
    DB-->>A2: question and answer about Lucía
    A2-->>User: answers knowing the topic is vacation
```

- The agent object remembers nothing: the memory is in the file, and `thread_id` is the key.
  A different `thread_id` starts an empty conversation.
- If the program dies during a tool call, the history has a call with no result, and providers
  reject that. `_repair_interrupted_turn` adds an `ERROR` result before the next question.

## 9. Flow F: errors

Where a failure ends up depends on who can do something about it.

```mermaid
flowchart TD
    fail(["Something fails"]) --> where{"Where?"}

    where -->|"at startup"| known{"In STARTUP_ERRORS?"}
    known -->|"yes: missing key, wrong index, empty index"| exit["Clear message, program exits"]
    known -->|"no"| tb["Python traceback"]

    where -->|"inside a tool"| toolmsg["ERROR text as ToolMessage"]
    toolmsg --> model["The model reads it:<br/>retries, or asks the user"]

    where -->|"in the turn"| kind{"What kind?"}
    kind -->|"GraphRecursionError"| rec["status = recursion_limit"]
    kind -->|"quota, timeout, other"| err["status = error"]
    rec --> fallback["TurnTrace with a fixed Spanish answer"]
    err --> fallback
    fallback --> next["cli: the chat continues<br/>demo: stops if status = error"]
```

- **In tools**, expected failures (unknown or ambiguous name, no results, timeout) return an
  `ERROR:` text. `ToolNode(handle_tool_errors=True)` covers unexpected exceptions, so the model
  always gets an answer.
- **In the turn**, `run_turn` catches the exception and still returns a `TurnTrace`. If the final
  answer arrived exactly on the last allowed step, it is kept and `status` stays `ok`.

## 10. Design decisions

| Decision | Where | Why |
|---|---|---|
| Model and tools are passed in, not created inside | `ReActAgent.__init__`, `build_graph` | Tests use a scripted model, with no keys or network |
| Tools are closures over their dependencies | `build_tools` | Everything in the graph state is written to SQLite, and connections cannot be |
| A `Protocol` for the knowledge base | `KnowledgeBase` | Switching `hybrid` and `fake` does not touch the tools |
| System prompt outside the state | `build_window` | It is never duplicated or trimmed, and a new prompt also applies to old conversations |
| Only the sent window is trimmed | `build_window` | The full history stays in SQLite |
| `ensure_index` creates, `open_populated_index` does not | `index_setup.py` | An empty index would leave the search running on BM25 alone without anyone noticing |
| One index per embedding provider | `AppSettings.resolved_index_name` | Vectors from different models cannot be compared |
