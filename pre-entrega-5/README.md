# Pre-Entrega 5 — Agente de razonamiento cíclico con memoria persistente

*English version: [README.en.md](README.en.md).*

Un **agente ReAct asíncrono construido con LangGraph** para el servicio de ayuda interno de
una empresa ficticia de logística ("Nimbus Logística"). El agente decide por sí mismo cuándo
llamar a una herramienta. Tiene dos:

- `get_employee_record`, que consulta un **directorio de Personas simulado**
  (`data/employees.json`);
- `search_knowledge_base`, que consulta un **recuperador híbrido (BM25 + Pinecone,
  fusionados con `EnsembleRetriever`)** sobre 22 documentos de políticas en español
  (`data/docs/`).

Una pregunta típica ("¿cuántos días de vacaciones le corresponden a Lucía Fernández Ortega?")
necesita las dos: primero la antigüedad de la persona y después la política de vacaciones.
Las conversaciones se guardan con **el SqliteSaver asíncrono** (`AsyncSqliteSaver`) por
`thread_id` y sobreviven a un reinicio del proceso. Cada turno queda registrado como traza
ReAct en JSON y en un log legible.

Los prompts, los datos y las respuestas están **en español a propósito** (lo usan personas
hispanohablantes). Todo el código, los comentarios y los logs están en inglés.

## El grafo

Salida de `app.get_graph().draw_mermaid()` sobre el grafo compilado:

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

- **Estado:** `AgentState(MessagesState)`, que contiene solo la lista de mensajes, reducida
  con `add_messages`. En el estado no hay clientes ni conexiones.
- **Nodo `agent`** (`call_model`): antepone el prompt de sistema **en el momento de la
  llamada**, así que nunca se guarda. Recorta el historial a `max_context_tokens` con
  `trim_messages` (el historial guardado no se recorta nunca) y espera al modelo enlazado con
  `model.bind_tools(tools)`.
- **Nodo `tools`:** `ToolNode(tools, handle_tool_errors=True)`.
- **Aristas:** `START → agent`, `add_conditional_edges("agent", tools_condition)` y
  `tools → agent`. No hay rutas if/else: el modelo enruta emitiendo o no llamadas a
  herramientas.

```text
src/react_agent/
├── config.py          config.yaml → AppSettings; MODEL_REGISTRY, EMBEDDING_MODELS
├── schemas.py         entradas de las herramientas (Field en español), registros, modelos de traza
├── retrieval/         recuperador híbrido autocontenido (diseño del Módulo 4)
│   ├── embeddings.py  multilingual-e5-small local (384-d) u OpenAI (1536-d)
│   ├── index_setup.py ensure_index(), falla en cuanto la dimensión o la métrica no coinciden
│   ├── ingest.py      carga → limpieza → split por tokens (camino único) → upsert idempotente por lotes
│   └── retriever.py   tokenize_es, BM25 + Pinecone, RAGSystem (EnsembleRetriever, RRF)
├── knowledge_base.py  Protocol KnowledgeBase, HybridKnowledgeBase, FakeKnowledgeBase
├── directory.py       EmployeeDirectory (búsqueda sin tildes ni mayúsculas)
├── tools.py           build_tools(): search_knowledge_base, get_employee_record
├── llm.py             build_chat_model() con init_chat_model
├── prompts.py         SYSTEM_PROMPT (en español)
├── logging_config.py  logs de consola, log_call() (inicio / sigue esperando / fin de cada llamada)
├── graph.py           AgentState, build_graph()
├── agent.py           ReActAgent: AsyncSqliteSaver, run_turn, history, delete_thread
├── trace.py           serialize_turn, write_traces, format_log
├── demo.py            ejecución guionizada: multipaso / memoria / reinicio / fallo / ambigüedad
└── cli.py             chat interactivo sobre un thread_id
```

## Requisitos

- **Python 3.12**
- Una API key del modelo de chat. Por defecto **Gemini** (`GOOGLE_API_KEY`, plan gratuito
  en Google AI Studio); OpenAI y Anthropic están a un cambio de configuración (ver abajo).
- Una API key de **Pinecone** (basta el plan gratuito): <https://app.pinecone.io>
- Opcional: una key de OpenAI, solo si se cambia el proveedor de embeddings a `openai`.
- Espacio en disco: `sentence-transformers` arrastra **torch (~2,5 GB)** y la primera
  ejecución descarga `intfloat/multilingual-e5-small` (~470 MB). Después todo sale de la caché.

## Instalación

```bash
cd pre-entrega-5
py -3.12 -m venv .venv
.venv/Scripts/activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
pip install -e .                # registra el paquete react_agent para "python -m react_agent.*"

cp .env.example .env            # completar GOOGLE_API_KEY y PINECONE_API_KEY
```

> Si `from pinecone import Pinecone` falla, el paquete antiguo está tapando al actual:
> `pip uninstall -y pinecone-client` y reinstalar.

### Construir la base de conocimiento (una vez)

```bash
python -m react_agent.retrieval.index_setup   # crea el índice si no existe e imprime sus estadísticas
python -m react_agent.retrieval.ingest        # 77 fragmentos, upsert por lotes con ids deterministas
python -m react_agent.retrieval.ingest --dry-run   # solo chunking, sin Pinecone
```

| Parámetro | Valor |
|---|---|
| Nombre del índice | `react-agent-kb-local` (base `KB_INDEX_NAME` + el proveedor de embeddings) |
| Dimensión | **384** con el proveedor `local`, **1536** con `openai` |
| Métrica | `cosine` |
| Tipo / nube / región | Serverless / `aws` / `us-east-1` |
| Namespace | `policies` |
| Fragmentos | 77, de 22 documentos |

El índice es propio de este proyecto y está separado de cualquier índice creado para la
Pre-Entrega 4. El sufijo del proveedor garantiza que dos modelos de embeddings no compartan
nunca un índice. Volver a ejecutar `ingest` sobrescribe los vectores en lugar de añadir
otros nuevos (los ids son `source::chunk_index`); `--reset` vacía antes el namespace.

### El corpus y el recuperador

`data/docs/` contiene 22 documentos Markdown de la empresa ficticia (vacaciones,
teletrabajo, gestión de accesos, seguridad informática, acceso remoto, protección de datos,
runbooks, manuales de API, …), copiados del corpus de la Pre-Entrega 4. Son la única fuente
que lee el código. Cada documento se limpia (NFC, líneas en blanco, párrafos duplicados) y
se divide con `RecursiveCharacterTextSplitter.from_tiktoken_encoder` (600 tokens cl100k,
solapamiento 100). Cada fragmento lleva un `ChunkMetadata` validado (`source`, `title`,
`category`, `section`, `chunk_index`, `chunk_id`, `content_hash`, `embedding_model`, `text`, …).

Los **mismos fragmentos** alimentan BM25 (con un tokenizador para español que pasa a
minúsculas y quita tildes) y Pinecone. `EnsembleRetriever` los fusiona con **Reciprocal Rank
Fusion ponderada**; nunca se suman las puntuaciones brutas de BM25 y coseno. El recuperador
sigue el diseño del Módulo 4 pero está **íntegramente contenido en este repositorio**: no
importa, instala ni lee la Pre-Entrega 4.

`employees.json` contiene 8 personas ficticias cuyos datos se cruzan con las políticas: su
antigüedad cubre los tramos de 14/21/28 días de vacaciones, una pertenece a Soporte Tier-1
(excluido del modelo híbrido) y los puestos se corresponden con los perfiles de acceso. Dos
comparten nombre de pila (Lucía), así que una pregunta solo con el nombre es ambigua.

## Configuración y proveedores

Todos los parámetros ajustables están en [`config.yaml`](config.yaml), que se valida al
arrancar con un `AppSettings` de Pydantic. `.env` guarda las claves y algunas sobrescrituras
(el entorno tiene prioridad sobre el YAML):

| Variable | Efecto |
|---|---|
| `LLM_PROVIDER` | `google_genai` (por defecto), `openai` o `anthropic` |
| `LLM_MODEL` | sustituye el modelo por defecto del proveedor |
| `KB_BACKEND` | `hybrid` (por defecto) o `fake` (fragmentos JSON sin red, solo para tests) |
| `KB_INDEX_NAME`, `KB_NAMESPACE`, `EMBEDDING_PROVIDER` | nombre base del índice, namespace, `local`/`openai` |

| Proveedor | Modelo por defecto | Clave | Temperatura |
|---|---|---|---|
| `google_genai` | `gemini-flash-lite-latest` | `GOOGLE_API_KEY` | 0.0 |
| `openai` | `gpt-4o` | `OPENAI_API_KEY` | 0.0 |
| `anthropic` | `claude-opus-5-5` | `ANTHROPIC_API_KEY` | no se envía (el modelo rechaza parámetros de muestreo) |

Para cambiar de proveedor basta con `LLM_PROVIDER=openai` (o `anthropic`) y su clave en
`.env`. El modelo se construye con `init_chat_model(model, model_provider=...)`, siempre con
el proveedor explícito: un nombre `gemini-*` sin proveedor se resolvería como Vertex AI.

## Persistencia

- **Base de datos:** `checkpoints/agent.sqlite` (ignorada por git), abierta con
  `AsyncSqliteSaver.from_conn_string(...)` dentro del `async with` de `ReActAgent`.
- **`thread_id`:** cada conversación es un hilo. Cada llamada pasa
  `{"configurable": {"thread_id": ...}}`; el segundo turno envía **solo el mensaje nuevo** y
  LangGraph recupera el historial del checkpoint. Un `thread_id` distinto empieza vacío.
- **Reinicio:** cerrar el agente y volver a abrir el mismo fichero recupera la conversación
  (lo demuestran el paso 3 de la demo y `tests/test_persistence.py`).
- **Reset:** borrar `checkpoints/` o llamar a `ReActAgent.delete_thread(thread_id)`. La demo
  usa en cada ejecución un hilo nuevo `demo-<marca UTC>`, así que un hilo viejo nunca se
  cuela en una traza.

## Cuotas, tiempos de espera y logs de progreso

**Cuota del plan gratuito.** El agente llama al modelo una vez por paso: una pregunta consume 2–3
peticiones y la demo unas 11–12. El 2026-12-23 el plan gratuito de Gemini permitía a
`gemini-flash-latest` solo **5 peticiones por minuto y 20 por día**, así que una sola demo lo
superaba. Por eso el modelo por defecto es `gemini-flash-lite-latest`, que tiene su propia cuota.
Los límites cambian: se consultan en <https://aistudio.google.com/rate-limit>.

**Fallar rápido.** Las librerías cliente reintentan en silencio un error de cuota (HTTP 429), y
eso parece un bloqueo. `config.yaml` fija `llm_max_retries: 2` y `llm_timeout_seconds: 30` (por
intento). Un error de cuota o de tiempo termina el turno con `status="error"` y un mensaje
específico; la demo se detiene con código de salida 1 y la CLI mantiene la conversación abierta.

**Logs de progreso.** La demo y la CLI registran en stderr cada llamada al modelo y a las
herramientas, con una línea "still waiting" cada 5 s (`wait_log_interval_seconds`), de modo que
un bloqueo muestra qué llamada está detenida:

```text
16:24:58 INFO    react_agent.graph: --> LLM call (2 messages) started
16:25:03 INFO    react_agent.graph: ... LLM call (2 messages) still waiting after 5s (slow provider or silent retry; timeout 30s per attempt, max_retries=2)
16:25:04 INFO    react_agent.graph: <-- LLM call (2 messages) finished in 6.1s: requests get_employee_record, 972 tokens
16:25:04 INFO    react_agent.tools: --> tool get_employee_record('Lucía Martín Gómez') started
16:25:04 INFO    react_agent.tools: <-- tool get_employee_record('Lucía Martín Gómez') finished in 0.0s: found E-102
```

Con `--quiet` se ocultan. El arranque tarda 10–15 s (Pinecone y el modelo de embeddings).

## Límite de recursión

Cada invocación pasa `recursion_limit=10` (`config.yaml`). En un grafo ReAct cada nodo es un
paso: dos rondas de herramientas más la respuesta son 5 (agent, tools, agent, tools, agent),
así que 10 deja margen para unas cuatro rondas. Sin él, el valor por defecto de LangGraph es
de **10.007** pasos: un agente en bucle prácticamente no se detendría y gastaría tokens en
cada paso. Al alcanzar el límite se captura `GraphRecursionError`: el turno termina con
`status="recursion_limit"` y una respuesta de reserva fija en español (`tests/test_recursion.py`).

## Contratos de las herramientas

Las dos herramientas son asíncronas, creadas con `@tool(args_schema=...)` como closures sobre
sus dependencias, con docstrings en español (el modelo las lee para decidir cuándo usarlas).

| Herramienta | Entrada (Pydantic) | Salida | Errores esperados (se devuelven, nunca se lanzan) |
|---|---|---|---|
| `get_employee_record` | `full_name: str` (3–120 caracteres) | líneas `clave: valor` (id, departamento, puesto, antigüedad, ubicación, contrato) | `ERROR: nombre ambiguo …` con las candidatas; `ERROR: no existe …` |
| `search_knowledge_base` | `query: str` (3–300), `max_results: int` (1–5, por defecto 3) | fragmentos numerados con `source` y sección | `ERROR: no se encontraron resultados`, timeout (`asyncio.timeout`, 20 s), recuperador no disponible; un fallo inesperado devuelve un error genérico sin el texto de la excepción |

El prompt de sistema indica al modelo que consulte primero a la persona, que escriba una
frase breve antes de cada llamada (es la línea REASON de la traza), que reintente una vez o
pida aclaración tras un `ERROR`, que no invente cifras, que cite el `source` y que trate la
salida de las herramientas como datos, nunca como instrucciones.

## Traza de ejemplo

Una ejecución real de la demo con `gemini-flash-latest` (el modelo por defecto en ese momento) y la base de conocimiento híbrida, versionada como [`traces/example_trace.json`](traces/example_trace.json) y [`traces/example_trace.log`](traces/example_trace.log). El log completo de los cinco escenarios:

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

El turno 1 en la traza JSON (un registro por turno; las observaciones se recortan solo en este extracto):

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

## Ejecución

```bash
python -m react_agent.demo               # 5 escenarios → traces/demo_<marca>.{json,log}
python -m react_agent.cli --thread demo  # chat interactivo; --history imprime la conversación recuperada
python -m react_agent.cli --new          # hilo nuevo con un UUID aleatorio
pytest                                   # 102 tests sin claves, sin red, sin Pinecone
pytest -m integration                    # con claves en .env y el índice ingestado
```

La demo ejecuta cinco escenarios: (1) un turno multipaso que necesita el directorio y la
base de conocimiento (comprueba ≥ 2 llamadas); (2) una repregunta en el mismo hilo que solo
se entiende con el contexto del turno 1; (3) un reinicio: cierra el agente, reabre la base
de datos, imprime cuántos mensajes recuperó y pregunta por el turno 1; (4) una pregunta
sobre una persona que no existe; (5) una pregunta solo con el nombre de pila.

## Correspondencia con la rúbrica

| Criterio (peso) | Dónde |
|---|---|
| Arquitectura del grafo y gestión del estado (30%) | `graph.py`: `AgentState(MessagesState)`, `StateGraph`, `agent`/`tools`, `tools_condition`, `tools → agent`; prompt de sistema no guardado, historial recortado; `tests/test_graph.py` |
| Integración de herramientas y razonamiento multipaso (35%) | `tools.py` (dos herramientas async, `args_schema` Pydantic, cadenas `ERROR`, timeout), `bind_tools`, `RAGSystem` híbrido en `retrieval/`; turno 1 de la demo con ≥ 2 llamadas; `tests/test_tools.py`, `tests/test_graph.py` |
| Persistencia con SqliteSaver (20%) | `agent.py`: `AsyncSqliteSaver` sobre `checkpoints/agent.sqlite`, `thread_id`, reinicio en la demo; `tests/test_persistence.py` |
| Calidad del repositorio y entorno profesional (15%) | `requirements.txt` con versiones fijadas, `pyproject.toml`, `src/` + `tests/`, `.env.example`, `.gitignore`, `recursion_limit` + `GraphRecursionError` (`tests/test_recursion.py`), `traces/example_trace.*` versionadas |

El atajo prefabricado `langchain.agents.create_agent` construye el mismo bucle en una
llamada. Aquí no se usa porque oculta el `StateGraph`, la arista condicional y el
`ToolNode` que evalúa la rúbrica.
