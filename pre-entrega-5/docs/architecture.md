# Guía de arquitectura

*Versión en inglés: [architecture.en.md](architecture.en.md). Instalación y uso: [README.md](../README.md).*

Cómo se relacionan las clases y funciones de `react_agent`, y qué ocurre en cada flujo principal.

## 1. El proyecto en un minuto

Un usuario hace una pregunta en español. Un modelo de lenguaje decide si necesita datos y, en ese
caso, cuál de las dos herramientas llama: el directorio de empleados o la búsqueda de políticas.
Lee el resultado y vuelve a decidir, hasta que puede responder. Ese ciclo es el **bucle ReAct**.
La conversación se guarda en SQLite con un `thread_id`, así que se puede retomar más tarde.

Hay dos etapas separadas:

- **Preparación, una sola vez:** `index_setup` e `ingest` suben las políticas a Pinecone.
- **Uso, muchas veces:** `demo` y `cli` arrancan el agente y le hacen preguntas.

Orden recomendado para leer el código:

1. [`graph.py`](../src/react_agent/graph.py): el bucle en sí, en `build_graph`.
2. [`agent.py`](../src/react_agent/agent.py): `ReActAgent.run_turn`, que ejecuta el bucle para una pregunta.
3. [`tools.py`](../src/react_agent/tools.py): lo que el modelo puede llamar.
4. [`knowledge_base.py`](../src/react_agent/knowledge_base.py) y
   [`retriever.py`](../src/react_agent/retrieval/retriever.py): cómo se buscan las políticas.
5. [`demo.py`](../src/react_agent/demo.py): `build_runtime`, donde se unen todas las piezas.

## 2. Capas y módulos

Las flechas significan "usa". Casi todas van hacia abajo; las dos que suben desde `retriever.py` son
funciones que comparte con los comandos de preparación.

```mermaid
flowchart TB
    subgraph entry["Puntos de entrada"]
        cli["cli.py"]
        demo["demo.py"]
        ingest_cmd["retrieval/ingest.py"]
        setup["retrieval/index_setup.py"]
    end
    subgraph core["Núcleo del agente"]
        agent["agent.py<br/>ReActAgent"]
        graph_mod["graph.py<br/>build_graph"]
        trace["trace.py"]
        llm["llm.py<br/>build_chat_model"]
    end
    subgraph access["Herramientas y acceso a datos"]
        tools["tools.py<br/>build_tools"]
        kb["knowledge_base.py"]
        directory["directory.py"]
        retriever["retrieval/retriever.py<br/>RAGSystem"]
        embeddings["retrieval/embeddings.py"]
    end
    subgraph external["Sistemas externos y archivos"]
        sqlite[("SQLite<br/>checkpoints")]
        provider["Proveedor del LLM"]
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

No aparecen en el diagrama, para que se pueda leer:

- `config.py` (`get_settings`) lo usan casi todos los módulos; convierte `config.yaml` y `.env` en
  un único objeto `AppSettings`.
- `schemas.py` define los datos que viajan entre módulos, y `logging_config.py` los logs de progreso.
- `demo.py` también construye la base de conocimiento y el directorio que pasa a `build_tools`.
- `graph.py` no importa `tools.py` ni `llm.py`: recibe el modelo y las herramientas como argumentos.

`ingest.py` e `index_setup.py` tienen dos papeles: se ejecutan como comandos y, además, el
recuperador importa funciones de ellos.

## 3. Clases

Hay pocas clases. Buena parte de la lógica está en funciones, así que los diagramas van acompañados
de una tabla con las funciones que las conectan.

### 3.1 El lado del agente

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
    ReActAgent --> AsyncSqliteSaver : abre y cierra
    ReActAgent ..> AgentState : ejecuta un grafo sobre
    ReActAgent ..> TurnTrace : devuelve
    TurnTrace *-- TraceStep
    TraceStep *-- ToolCallRecord
    KnowledgeBase <|.. HybridKnowledgeBase
    KnowledgeBase <|.. FakeKnowledgeBase
    KnowledgeBase ..> KnowledgeSnippet : devuelve
    HybridKnowledgeBase --> RAGSystem : delega en
    EmployeeDirectory o-- EmployeeRecord
```

- `MessagesState` y `AsyncSqliteSaver` son de LangGraph.
- `KnowledgeBase` es un `Protocol`: las dos implementaciones no heredan de él, solo tienen un método
  `search` con la misma firma.
- `ReActAgent` no tiene relación con `KnowledgeBase` ni con `EmployeeDirectory`. Solo las
  herramientas los conocen.

### 3.2 Recuperación y configuración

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
    EnsembleRetriever o-- BM25Retriever : por palabras
    EnsembleRetriever o-- PineconeRetriever : por significado
    RAGSystem ..> RetrievedChunk : devuelve
    BM25Retriever ..> ChunkMetadata : fragmentos con
    PineconeRetriever ..> ChunkMetadata : fragmentos con
    RAGSystem ..> AppSettings : get_settings
    AppSettings ..> ModelSpec : MODEL_REGISTRY
    AppSettings ..> EmbeddingModelSpec : EMBEDDING_MODELS
```

`PineconeRetriever` es una etiqueta de este diagrama, no una clase del código: es el objeto que
devuelve `build_vector_retriever`.

### 3.3 Las funciones que conectan las clases

| Función | Quién la llama | Qué devuelve |
|---|---|---|
| `build_runtime` (`demo.py`) | `run_demo`, `chat` | el modelo y la lista de herramientas |
| `build_chat_model` (`llm.py`) | `build_runtime` | el modelo de chat configurado |
| `build_knowledge_base` (`knowledge_base.py`) | `build_runtime` | `HybridKnowledgeBase` o `FakeKnowledgeBase` |
| `build_tools` (`tools.py`) | `build_runtime` | `get_employee_record` y `search_knowledge_base` |
| `build_graph` (`graph.py`) | `ReActAgent.__aenter__` | el `StateGraph` sin compilar |
| `build_window` (`graph.py`) | `call_model`, en cada llamada al modelo | el prompt de sistema y el historial que cabe |
| `load_chunks` (`ingest.py`) | `ingest`, `RAGSystem` | los documentos divididos en fragmentos |
| `serialize_turn` (`trace.py`) | `ReActAgent.run_turn` | el `TurnTrace` del turno |

## 4. Flujo A: arranque

Esta es la secuencia de `python -m react_agent.cli` o `react_agent.demo` con el backend `hybrid`,
que es el predeterminado. Casi todo el tiempo de arranque se va en Pinecone y el modelo de embeddings.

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
    RAG->>RAG: load_chunks() y build_bm25_retriever()
    RAG->>RAG: open_populated_index() y build_embeddings()
    Runtime->>Runtime: build_tools(kb, directory)
    Runtime-->>Main: modelo, herramientas
    Main->>Agent: async with ReActAgent(model, tools)
    Agent->>DB: abre AsyncSqliteSaver y setup()
    Agent->>Agent: build_graph(model, tools).compile(checkpointer)
    Agent-->>Main: agente listo
```

## 5. Flujo B: un turno

El flujo más importante. El ejemplo es el turno 1 de
[`example_trace.log`](../traces/example_trace.log): ¿cuántos días de vacaciones le corresponden a
Lucía Fernández Ortega? Necesita las dos herramientas.

```mermaid
sequenceDiagram
    actor User as Usuario
    participant Agent as ReActAgent<br/>(run_turn)
    participant Node as nodo agent<br/>(call_model)
    participant LLM as Proveedor del LLM
    participant Tools as nodo tools<br/>(ToolNode)
    participant DB as SQLite

    User->>Agent: pregunta + thread_id
    Agent->>DB: _repair_interrupted_turn(), history()
    DB-->>Agent: mensajes anteriores
    Agent->>Node: app.ainvoke(mensaje nuevo, config)

    Note over Node,Tools: Bucle ReAct, con un checkpoint tras cada paso
    Node->>LLM: build_window(): prompt de sistema + historial
    LLM-->>Node: llamada: get_employee_record
    Node->>Tools: tools_condition ve llamadas
    Tools-->>Node: ToolMessage con la ficha
    Node->>LLM: historial + ficha
    LLM-->>Node: llamada: search_knowledge_base
    Node->>Tools: tools_condition ve llamadas
    Tools-->>Node: ToolMessage con fragmentos de la política
    Node->>LLM: historial + ficha + fragmentos
    LLM-->>Node: respuesta final, sin llamadas

    Node-->>Agent: tools_condition lleva a END
    Agent->>Agent: serialize_turn(solo los mensajes nuevos)
    Agent-->>User: TurnTrace con final_answer
```

- **¿Quién decide?** El modelo. `tools_condition` solo mira si su último mensaje trae llamadas a
  herramientas: si las trae, va a `tools`; si no, termina.
- **¿Cuántos pasos?** Cada visita a un nodo cuenta como uno, así que este turno usa 5 de los 10 que
  permite `recursion_limit`.
- **¿Qué se guarda?** La pregunta, los mensajes del modelo y los resultados de las herramientas. El
  prompt de sistema se añade en cada llamada al modelo y nunca se guarda.

## 6. Flujo C: búsqueda en la base de conocimiento

Lo que ocurre dentro de una llamada a `search_knowledge_base`. Se combinan dos búsquedas con
virtudes distintas: BM25 encuentra palabras exactas y Pinecone, significados parecidos.

```mermaid
sequenceDiagram
    participant Tool as search_knowledge_base
    participant KB as HybridKnowledgeBase
    participant RAG as RAGSystem<br/>(hilo aparte)
    participant Ens as EnsembleRetriever
    participant BM as BM25Retriever
    participant PC as Pinecone

    Tool->>KB: search(query, max_results)
    KB->>RAG: asyncio.to_thread(get_top_k, query)
    RAG->>Ens: invoke(query)
    Ens->>BM: consulta, separada en palabras por tokenize_es
    BM-->>Ens: hasta 10 candidatos
    Ens->>PC: consulta, como embedding
    PC-->>Ens: hasta 10 candidatos
    Ens->>Ens: RRF ponderado, emparejando por chunk_id
    Ens-->>RAG: lista fusionada
    RAG-->>KB: como máximo top_k RetrievedChunk
    KB-->>Tool: como máximo max_results KnowledgeSnippet
    Tool-->>Tool: texto numerado con su source
```

- **RRF** (Reciprocal Rank Fusion) usa posiciones, no puntuaciones: cada búsqueda suma
  `peso / (60 + posición)` a un fragmento. El que queda bien situado en ambas sube al principio.
- `asyncio.to_thread` está ahí porque `RAGSystem` es síncrono y bloquearía el bucle de eventos.
- La herramienta envuelve la búsqueda en `asyncio.timeout`, 20 segundos por defecto.

## 7. Flujo D: ingesta

`python -m react_agent.retrieval.ingest`, una vez o cuando cambien los documentos.

```mermaid
flowchart TD
    start(["ingest()"]) --> ensure["ensure_index()<br/>crea, o comprueba dimensión y métrica"]
    ensure --> reset{"¿--reset?"}
    reset -->|sí| wipe["reset_namespace()"]
    reset -->|no| load
    wipe --> load

    subgraph shared["load_chunks()"]
        load["load_documents()<br/>lee data/docs/*.md"] --> clean["clean_text()"]
        clean --> split["divisor: 600 tokens, solape 100"]
        split --> meta["ChunkMetadata<br/>chunk_id = source::chunk_index"]
    end

    meta --> oversized["report_oversized()"]
    oversized --> upsert["upsert_chunks()<br/>embeddings y subida por lotes"]
    upsert --> stale["delete_stale_vectors()"]
    stale --> wait["wait_until_queryable()"]
    wait --> done(["número de fragmentos"])

    upsert --> pinecone[("Pinecone")]
    meta -.->|"al arrancar el agente"| bm25["build_bm25_retriever()"]
```

- La flecha de puntos es la relación clave: el agente vuelve a ejecutar `load_chunks` al arrancar
  para construir BM25 en memoria. Así las dos búsquedas ven fragmentos idénticos con el mismo
  `chunk_id`, y eso es lo que permite a RRF emparejarlos.
- **Consecuencia:** si editas `data/docs/`, ejecuta `ingest` otra vez. Si no, BM25 usa el texto
  nuevo y Pinecone conserva el antiguo.
- `chunk_id` es siempre el mismo para el mismo archivo y posición, así que repetir la ingesta
  sobrescribe vectores en lugar de duplicarlos.

## 8. Flujo E: memoria entre reinicios

```mermaid
sequenceDiagram
    actor User as Usuario
    participant A1 as ReActAgent<br/>(primera ejecución)
    participant DB as SQLite<br/>(agent.sqlite)
    participant A2 as ReActAgent<br/>(segunda ejecución)

    User->>A1: run_turn("demo", "¿Cuántos días le corresponden a Lucía?")
    A1->>DB: guarda los checkpoints del hilo "demo"
    A1-->>User: respuesta
    Note over A1: el programa se cierra
    User->>A2: run_turn("demo", "¿Y a Andrés?")
    A2->>DB: carga el hilo "demo"
    DB-->>A2: pregunta y respuesta sobre Lucía
    A2-->>User: responde sabiendo que se habla de vacaciones
```

- El objeto agente no recuerda nada: la memoria está en el archivo y `thread_id` es la clave.
  Un `thread_id` distinto empieza una conversación vacía.
- Si el programa muere durante una llamada a una herramienta, el historial tiene una llamada sin
  resultado, y los proveedores lo rechazan. `_repair_interrupted_turn` añade un resultado `ERROR`
  antes de la siguiente pregunta.

## 9. Flujo F: errores

El destino de un fallo depende de quién puede hacer algo al respecto.

```mermaid
flowchart TD
    fail(["Algo falla"]) --> where{"¿Dónde?"}

    where -->|"al arrancar"| known{"¿Está en STARTUP_ERRORS?"}
    known -->|"sí: falta una clave, índice incorrecto o vacío"| exit["Mensaje claro, el programa termina"]
    known -->|"no"| tb["Traceback de Python"]

    where -->|"en una herramienta"| toolmsg["Texto ERROR como ToolMessage"]
    toolmsg --> model["El modelo lo lee:<br/>reintenta o pregunta al usuario"]

    where -->|"en el turno"| kind{"¿De qué tipo?"}
    kind -->|"GraphRecursionError"| rec["status = recursion_limit"]
    kind -->|"cuota, timeout, otro"| err["status = error"]
    rec --> fallback["TurnTrace con una respuesta fija en español"]
    err --> fallback
    fallback --> next["cli: el chat continúa<br/>demo: se detiene si status = error"]
```

- **En las herramientas**, los fallos previstos (nombre inexistente o ambiguo, sin resultados,
  timeout) devuelven un texto `ERROR:`. `ToolNode(handle_tool_errors=True)` cubre las excepciones
  inesperadas, así que el modelo siempre recibe una respuesta.
- **En el turno**, `run_turn` captura la excepción y aun así devuelve un `TurnTrace`. Si la
  respuesta final llegó justo en el último paso permitido, se conserva y `status` sigue en `ok`.

## 10. Decisiones de diseño

| Decisión | Dónde | Por qué |
|---|---|---|
| El modelo y las herramientas se reciben, no se crean dentro | `ReActAgent.__init__`, `build_graph` | Las pruebas usan un modelo con guion, sin claves ni red |
| Las herramientas son closures sobre sus dependencias | `build_tools` | Todo lo que hay en el estado del grafo se escribe en SQLite, y una conexión no se puede guardar |
| Un `Protocol` para la base de conocimiento | `KnowledgeBase` | Cambiar entre `hybrid` y `fake` no afecta a las herramientas |
| El prompt de sistema, fuera del estado | `build_window` | Nunca se duplica ni se recorta, y un prompt nuevo vale también para conversaciones antiguas |
| Solo se recorta la ventana que se envía | `build_window` | El historial completo sigue en SQLite |
| `ensure_index` crea, `open_populated_index` no | `index_setup.py` | Con un índice vacío, la búsqueda funcionaría solo con BM25 sin que nadie lo notara |
| Un índice por proveedor de embeddings | `AppSettings.resolved_index_name` | Los vectores de modelos distintos no se pueden comparar |
