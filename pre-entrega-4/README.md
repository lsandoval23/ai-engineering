# Pre-Entrega 4 — Sistema RAG escalable en la nube con Pinecone

Un **módulo de recuperación híbrida** sobre 22 documentos técnicos en español de una
empresa ficticia de logística ("Nimbus"): los ingesta en un índice **Pinecone
Serverless** con un esquema estricto de metadatos, recupera los 5 mejores fragmentos
combinando **BM25** (léxico) con **búsqueda vectorial** (semántica) mediante el
`EnsembleRetriever` de LangChain, y mide **Recall@5** y **Precision@5** sobre un golden
set de 13 preguntas.

```
data/docs/*.md ──▶ limpieza ──▶ chunking por tokens (600/100, cl100k) ──▶ 77 fragmentos
                                            │
                        ┌───────────────────┴───────────────────┐
                        ▼                                       ▼
              BM25Retriever (tokenize_es)          PineconeVectorStore (384-d)
                        │                                       │
                        └──────────▶ EnsembleRetriever ◀────────┘
                                     (RRF ponderado, id_key)
                                            │
                                            ▼
                            RAGSystem.get_top_k(consulta) -> 5 fragmentos
                                            │
                                            ▼
                    evaluate.py ──▶ Recall@5 / Precision@5 + baselines
```

**Solo recuperación:** no hay generación de respuestas con un LLM. El entregable es el
pipeline de recuperación y su medición.

Todo el código (identificadores, comentarios, docstrings, logs) está en inglés. El
español aparece solo donde lo lee la persona usuaria final: los documentos de
`data/docs/`, las preguntas del golden set y los valores de categoría.

## Requisitos

- **Python 3.12**
- Una cuenta y una API key de **Pinecone** (basta el plan gratuito) —
  <https://app.pinecone.io>
- Una API key de **OpenAI** *solo* si se cambia al proveedor de embeddings `openai`. El
  proveedor por defecto es local y no necesita ninguna clave.
- Espacio y paciencia en la primera ejecución: instalar `sentence-transformers` arrastra
  **torch (~2,5 GB)** y la primera ejecución descarga el modelo de embeddings
  **`intfloat/multilingual-e5-small` (~470 MB)** y la tabla `cl100k_base` de tiktoken.
  A partir de ahí todo queda en caché y funciona sin red.

## Instalación

```bash
cd pre-entrega-4
py -3.12 -m venv .venv
.venv/Scripts/activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
pip install -e .                # registra el paquete cloug_rag para "python -m cloud_rag.*"

cp .env.example .env            # y completar PINECONE_API_KEY
```

> Si `from pinecone import Pinecone` falla, el paquete antiguo está tapando al actual:
> `pip uninstall -y pinecone-client` y reinstalar.

## Cómo replicar el índice de Pinecone

Esta es la sección que pide la consigna. El índice **lo crea el código**, no se crea a
mano en la consola.

| Parámetro | Valor |
|---|---|
| Nombre del índice | `cloud-rag-hybrid-local` (base `INDEX_NAME` + el proveedor) |
| Dimensión | **384** con el proveedor `local`, **1536** con `openai` |
| Métrica | `cosine` |
| Tipo | Serverless |
| Nube / región | `aws` / `us-east-1` |
| Namespace | `dev` |

El nombre del índice lleva siempre el sufijo del proveedor. Dos modelos de embeddings no
comparten nunca un índice: sus vectores no son comparables ni siquiera con la misma
dimensión, y aquí las dimensiones además difieren, de modo que un índice compartido
fallaría en el primer upsert.

```bash
python -m cloud_rag.ingest --dry-run   # sin red: desglose de fragmentos, sin tocar Pinecone
python -m cloud_rag.index_setup        # crea si falta, valida si ya existe
python -m cloud_rag.ingest             # embebe y sube en lotes de 100
python -m cloud_rag.ingest             # al ejecutarlo dos veces el recuento no cambia
python -m cloud_rag.evaluate           # Recall@5 / Precision@5 + comparación de baselines
pytest                                 # suite offline; con clave, añadir -m integration
```

`index_setup` crea el índice solo cuando falta, consulta `status["ready"]` hasta que
esté listo, y lanza `IndexConfigurationError` cuando ya existe un índice con ese nombre
pero con otra dimensión u otra métrica, indicando ambos valores en el mensaje en lugar
de dejar que un vector de 384 dimensiones llegue a un índice de 1536 a mitad de un lote.

### Cambiar de proveedor de embeddings

```bash
EMBEDDING_PROVIDER=openai python -m cloud_rag.index_setup
EMBEDDING_PROVIDER=openai python -m cloud_rag.ingest
EMBEDDING_PROVIDER=openai python -m cloud_rag.evaluate
```

Esto crea y rellena un índice **distinto**, `cloud-rag-hybrid-openai`, de 1536
dimensiones. No hay que borrar nada y los dos nunca se mezclan.

Los proveedores viven en un único registro, `EMBEDDING_MODELS` en
`src/cloud_rag/config.py`. Es el único sitio donde se escribe el nombre de un modelo o
una dimensión, y la dimensión del índice se deriva de ahí. Añadir el
`all-MiniLM-L6-v2` del notebook del curso es una entrada más en ese registro.

## Chunking

| Parámetro | Valor |
|---|---|
| Unidad | tokens `cl100k_base` (fijada explícitamente) |
| Tamaño de fragmento | 600 tokens (el rango de la consigna es 500–800) |
| Solapamiento | 100 tokens |
| Splitter | `RecursiveCharacterTextSplitter.from_tiktoken_encoder` |
| Separadores | `\n## `, `\n\n`, `\n`, `. `, ` `, `` |
| Resultado | **77 fragmentos** a partir de 22 documentos |

`encoding_name` se pasa a propósito: si se omite, langchain-text-splitters cuenta con
GPT-2, de modo que esos "600 tokens" no serían los 600 tokens que nadie espera.

**`split_documents` es el único camino de chunking.** El recuperador BM25 consume
exactamente la misma salida que la ingesta en Pinecone, así que ambos recuperadores ven
fragmentos idénticos byte a byte; de lo contrario el ensemble trataría un mismo
fragmento procedente de dos recuperadores como dos documentos distintos y ninguno
recibiría el impulso de la fusión.

### Sobre dos unidades de token distintas

El chunking cuenta tokens **cl100k**; la ventana del modelo local son 512 tokens
**sentencepiece de XLM-R**. Son unidades distintas, por eso la comprobación de
truncamiento usa el tokenizador del propio modelo y no tiktoken. Con fragmentos de 600
tokens, **1 de los 77 fragmentos** supera la ventana y se le recorta la cola al
embeberlo; `ingest` imprime ese recuento en cada ejecución.

Como comparación, el `all-MiniLM-L6-v2` del notebook del curso se detiene en 256 word
pieces, de modo que aproximadamente los dos últimos tercios de *cada* fragmento completo
nunca llegaban al vector, y en silencio.

## Esquema de metadatos

Los metadatos de cada fragmento se construyen a través de un único modelo Pydantic,
`ChunkMetadata`, con `extra="forbid"`. Esa es la medida contra el *schema drift*: un
campo renombrado en un pipeline y no en otro falla aquí en la validación, en lugar de
hacer fallar un filtro de metadatos en silencio.

| Campo | Significado |
|---|---|
| `source` | Nombre del archivo, p. ej. `politica_vacaciones.md` — la unidad de relevancia |
| `title` | El H1 del documento |
| `category` | `seguridad`, `api`, `infraestructura`, `operaciones`, `rrhh` |
| `section` | El H2 más cercano por encima del fragmento |
| `chunk_index` | Posición dentro del archivo, desde 0 |
| `chunk_id` | `f"{source}::{chunk_index}"` — también el id del vector en Pinecone |
| `char_count` | Longitud del fragmento |
| `content_hash` | Primeros 16 caracteres hex del SHA-256 del texto |
| `embedding_model` | Modelo y prefijo de documento que produjeron el vector |
| `ingested_at` | ISO 8601, UTC |
| `text` | **El texto completo del fragmento**, para que una consulta devuelva vector + texto + fuente |

No hay campo `page`. La consigna lo menciona, pero solo tiene sentido en fuentes
paginadas; este corpus es Markdown y `section` es su equivalente estructural.

**Idempotencia:** `chunk_id` es el id del vector, así que volver a ejecutar la ingesta
sobrescribe los mismos registros en lugar de añadir nuevos. El notebook del curso no
pasa ids, el wrapper genera `uuid4`, y su propia salida registrada muestra un corpus de
4 fragmentos creciendo hasta 16 vectores entre ejecuciones.

### Filtrado por metadatos

```python
from cloud_rag.retriever import RAGSystem
rag = RAGSystem(metadata_filter={"category": {"$eq": "rrhh"}})
rag.get_top_k("¿Cuántos días de vacaciones me corresponden?")
```

## El golden set

`data/golden_set.json` — 13 casos. Las claves JSON están en inglés por convención del
repositorio; la correspondencia con las claves en español de la consigna es
**`pregunta` → `question`** y **`documento_id_esperado` → `expected_document_id`**.

```json
{
  "question": "¿Qué significa el código ERR-4012?",
  "expected_document_id": "catalogo_codigos_error.md",
  "type": "exact_term"
}
```

`type` es opcional y alimenta el desglose por tipo del informe:

| Tipo | Casos | Qué pone a prueba |
|---|---|---|
| `exact_term` | 5 | Siglas, códigos de error, nombres de producto — terreno de BM25 |
| `paraphrase` | 5 | Preguntas sin ninguna palabra de contenido en común con el documento — terreno vectorial |
| `distractor` | 3 | Formulaciones que se solapan con el documento *equivocado* |

El corpus está construido para que esto sea separable: cada término distintivo
(`SEC-07`, `ERR-4012`, `VPN-CORP`, `nimbusctl`, `X-Atlas-Key`) aparece en un único
documento, mientras que tres parejas de documentos comparten vocabulario a propósito
(`seguridad`↔`acceso_remoto`, `api_atlas`↔`codigos_error`, `runbook`↔`sla`).

## Métricas

| Métrica | Definición usada aquí |
|---|---|
| **Recall@5** | 1.0 si el documento esperado aparece entre los 5 recuperados, si no 0.0 |
| **Precision@5** | Resultados coincidentes entre los 5 primeros, **dividido por k = 5** |

La relevancia es **a nivel de documento**: un fragmento cuenta cuando su `source`
coincide con el `expected_document_id`, que es como lo define el curso.

Dos decisiones que conviene explicitar. Recall@5 usa la definición de *hit rate* del
curso ("¿está el documento correcto entre los 5 recuperados?"); con exactamente un
documento relevante por pregunta coincide con el recall de manual. Y Precision@5 divide
por **k**, no por el número de resultados devueltos: la consigna dice "qué porcentaje de
*los 5* recuperados", y dividir por `len(results)` infla la cifra en silencio cada vez
que vuelven menos de 5.

Como cada documento aporta entre 3 y 5 fragmentos y k es 5, Precision@5 está acotada muy
por debajo de 1.0 por construcción. Hay que leerla como una señal *relativa* entre
variantes.

## Resultados de la evaluación

Registrados el 21-09-2026 contra `cloud-rag-hybrid-local` (77 fragmentos, 22 documentos,
namespace `dev`, proveedor `local` / multilingual-e5-small / 384-d).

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

Por tipo de pregunta, en las tres variantes:

| Tipo | n | BM25 R@5 | Vector R@5 | Híbrido R@5 | BM25 P@5 | Vector P@5 | Híbrido P@5 |
|---|---|---|---|---|---|---|---|
| `exact_term` | 5 | 1.000 | 1.000 | 1.000 | 0.600 | 0.680 | 0.640 |
| `paraphrase` | 5 | 0.000 | 0.600 | 0.600 | 0.000 | 0.280 | 0.160 |
| `distractor` | 3 | 0.667 | 1.000 | 1.000 | 0.200 | 0.267 | 0.267 |

Barrido de pesos del híbrido (`--weights BM25 VECTOR`):

| Pesos | Recall@5 | Precision@5 |
|---|---|---|
| 0.7 / 0.3 | 0.615 | 0.308 |
| 0.5 / 0.5 (por defecto) | 0.846 | 0.369 |
| 0.3 / 0.7 | 0.846 | 0.400 |
| 0.2 / 0.8 | 0.846 | 0.400 |

### Qué dicen realmente estos números

**Las métricas discriminan.** Las tres variantes difieren en ambas métricas, y el
desglose por tipo separa con claridad: BM25 obtiene 1.000 en términos exactos y **0.000
en paráfrasis**, que es exactamente la división léxico frente a semántico de manual. Eso
es justo lo que el notebook de pistas del curso no puede mostrar, porque su corpus de 4
fragmentos deja todas las configuraciones clavadas en Recall@5 = 1.00 y
Precision@5 = 0.25.

**El híbrido no supera al vectorial en este corpus, y ese es el resultado honesto.**
Empata en recall (0.846) y pierde en precisión (0.369 frente a 0.431). Desplazar peso
hacia el lado vectorial recupera algo de precisión, pero nunca supera al vectorial solo.

El motivo se ve en los datos por pregunta: **no hay ninguna pregunta del golden set en la
que BM25 acierte y el recuperador vectorial falle.** `multilingual-e5-small` maneja las
siglas y los códigos de error igual de bien que BM25, porque tokens como `ERR-4012`,
`VPN-CORP` o `X-Atlas-Key` aparecen literalmente en el texto y sobreviven a la
tokenización por subpalabras. Se probaron también consultas formadas únicamente por un
identificador suelto (`ERR-6003`, `bastion-nl`, `ONB-01`, `X-Billing-Key`) y el
recuperador vectorial las encuentra todas.

BM25, por tanto, no aporta recall propio, y en las preguntas de paráfrasis aporta
respuestas equivocadas con mucha confianza que desplazan hacia abajo a los aciertos
vectoriales en la fusión por posiciones. Eso es RRF funcionando exactamente como está
diseñado —fusiona posiciones y BM25 está seguro de los documentos equivocados—, no un
defecto de la implementación.

La lección general es la que merece la pena llevarse del ejercicio: un modelo de
embeddings multilingüe moderno estrecha el hueco que la búsqueda híbrida vino a cubrir.
La recuperación híbrida compensa su coste cuando el lado léxico encuentra algo que el
denso no puede, y en un corpus español de 22 documentos con identificadores dentro del
vocabulario, no es el caso. Cabría esperar que sí compensara con códigos de producto
fuera de vocabulario, jerga muy específica, muchos documentos casi duplicados, o un
modelo de embeddings más débil o monolingüe.

Los pesos por defecto se mantienen en 0.5 / 0.5, como fija la especificación. El barrido
anterior documenta que 0.3 / 0.7 mide mejor en este corpus, y `--weights 0.3 0.7` lo
selecciona.

## Fusión: por qué RRF y no una suma

`EnsembleRetriever` implementa **Reciprocal Rank Fusion ponderado**: cada documento
puntúa `sum(peso / (60 + posición))` sobre los recuperadores que lo devolvieron. Usa
únicamente *posiciones*, así que no necesita normalizar puntuaciones, y un documento bien
colocado por ambos recuperadores gana a uno que solo uno coloca primero.

**En este repositorio no se suman nunca las puntuaciones crudas de BM25 y de coseno.** No
comparten escala —BM25 no está acotada y depende del corpus, el coseno vive en [-1, 1]—
así que una suma directa deja que domine la que resulte numéricamente mayor. Es el error
sobre el que el material del curso avisa tres veces.

La fusión se apoya en `id_key="chunk_id"` en lugar de en `page_content`, de modo que el
mismo fragmento devuelto por ambos recuperadores se colapsa en una única puntuación
fusionada en vez de competir consigo mismo.

### BM25 adaptado al español

El preprocesamiento por defecto de `BM25Retriever` es `text.split()`: sin pasar a
minúsculas, sin quitar puntuación y sin plegar acentos. Para el español eso significa que
`Vacaciones` no casa con `vacaciones`, `contraseñas?` no casa con `contraseñas` y
`política` no casa con `politica`. `tokenize_es` pasa a minúsculas, aplica NFKD, elimina
las marcas de combinación y extrae tokens `\w+`. Las siglas sobreviven en minúscula
(`2FA` → `2fa`) y siguen casando, porque las consultas reciben el mismo tratamiento.

## Tests

```bash
pytest                  # 75 tests, sin API key y sin red
pytest -m integration   # 6 más, requieren PINECONE_API_KEY
```

| Archivo | Qué cubre |
|---|---|
| `test_metrics.py` | Acierto, fallo, resultados más allá de k, y que precision divide por k |
| `test_chunking.py` | ≥30 fragmentos, techo de tokens, ids deterministas, metadatos válidos |
| `test_schemas.py` | `extra="forbid"`, el golden set parsea, cada documento esperado existe |
| `test_config.py` | Dimensiones del registro, nombre de índice por proveedor, cada validador |
| `test_index_setup.py` | Argumentos de creación, desajuste de dimensión/métrica, espera de readiness |
| `test_retriever.py` | `tokenize_es`, exactamente 5 resultados únicos, RRF premia la coincidencia |
| `test_integration.py` | Índice real: ingestar dos veces no cambia el recuento |

Pinecone se simula con un `FakePinecone` escrito a mano en `tests/conftest.py`, y el
recuperador vectorial con un `StaticRetriever(BaseRetriever)`; ambos se inyectan por
parámetros del constructor en lugar de parchear la librería. Un `MagicMock` aceptaría
cualquier llamada y ocultaría un cambio de firma del SDK; un doble que tiene que
escribir la forma real falla de forma ruidosa.

## Estructura

```
pre-entrega-4/
├── CLAUDE.md               convenciones para sesiones asistidas por IA
├── config.yaml             todos los parámetros, validados en AppSettings
├── .env.example            PINECONE_API_KEY / OPENAI_API_KEY / INDEX_NAME / ...
├── requirements.txt        versiones exactas, con fecha
├── data/
│   ├── docs/               22 documentos Markdown en español
│   └── golden_set.json     13 preguntas de referencia
├── src/cloud_rag/
│   ├── config.py           registro de proveedores, AppSettings, overrides de .env
│   ├── schemas.py          ChunkMetadata, RetrievedChunk, GoldenCase, informes
│   ├── embeddings.py       build_embeddings(), comprobación de la ventana del modelo
│   ├── index_setup.py      ensure_index(), IndexConfigurationError
│   ├── ingest.py           cargar, limpiar, partir (camino único), upsert por lotes
│   ├── retriever.py        tokenize_es, BM25 + Pinecone, RAGSystem
│   └── evaluate.py         métricas, evaluate(), informe de consola
└── tests/
```

Los parámetros viven en `config.yaml`, validados por `config.py`. Los secretos viven solo
en `.env`, que está en `.gitignore`. `INDEX_NAME`, `NAMESPACE` y `EMBEDDING_PROVIDER`
pueden fijarse también por entorno, que tiene prioridad sobre el YAML, porque la consigna
pide `INDEX_NAME` en `.env`.

## Correspondencia con la rúbrica

| Criterio | Dónde |
|---|---|
| Configuración e Infraestructura Cloud (15%) | `index_setup.py`, `.env`, esta sección |
| Pipeline de Ingesta y Gestión de Metadatos (25%) | `ingest.py`, `schemas.ChunkMetadata` |
| Implementación del Recuperador Híbrido (35%) | `retriever.RAGSystem` sobre `EnsembleRetriever` |
| Evaluación Cuantitativa de Métricas (25%) | `evaluate.py` |

Los datos y las preguntas están en español por diseño: lo que se mide es la calidad de
recuperación en español, que es también la razón de que el modelo de embeddings por
defecto sea multilingüe y no el modelo entrenado en inglés del notebook del curso.
