# Local LLM, agent and RAG implementation

## Local-first model runtime

Ollama is an optional Docker Compose profile. Enable it with:

```bash
docker compose --profile llm up -d ollama
docker compose exec ollama ollama pull qwen2.5:3b
```

Set `MODEL_NAME` and `OLLAMA_BASE_URL` in `.env` as required. The API does
not require Ollama to start; model-backed features are explicitly opt-in.

## Memory and interactive inference

The local Compose profile targets the 8 GB M2 machine with a 3 GiB container
ceiling, one parallel generation, one loaded model and a queue of two. This
ceiling does not reserve memory or change Docker Desktop's global allocation.
The existing `qwen2.5:3b` model remains the default. The observed OOM could
reflect model weights, context/KV cache, concurrent requests and memory used
by the other services. The precise cause requires runtime measurements.

RAG and NL-to-SQL both request a 2,048-token context and at most 256 generated
tokens. Retrieved RAG context is capped at 3,600 characters including serialized
excerpt IDs and text. Character counts are an approximate input budget, and tokenization
can still exceed the context window. Ollama keeps the model warm for 60 seconds
after a request and unloads it when idle. Active generations are not explicitly
unloaded. Cold starts can take longer.

The API accepts bounded overrides through `OLLAMA_NUM_CTX` (512–2048),
`OLLAMA_NUM_PREDICT` (1–512), `OLLAMA_KEEP_ALIVE_SECONDS` (0–300),
`OLLAMA_CONNECT_TIMEOUT_SECONDS` (1–30) and
`OLLAMA_READ_TIMEOUT_SECONDS` (10–300). Defaults are 2048, 256, 60, 5 and 120.
The Compose health check verifies that the configured model is present using
`ollama show`; it does not run inference or prove sufficient free memory.
An absent model leaves the optional service unhealthy until it is installed.

After explicitly approving any service recreation needed to apply Compose
changes, observe memory with `docker stats --no-stream` and test one short
question at a time. Compare cold and warm latency, inspect Ollama logs after
failures, and check remaining host and Docker memory. Reduce context or
generation limits if necessary. The 3 GiB ceiling can itself cause an OOM
if the model needs more memory; assess measurements before changing it. Avoid
running model training alongside inference on this machine.

The API reports timeouts as HTTP 504, unavailable or busy models as 503, and
invalid upstream responses as 502. A client timeout does not guarantee that
Ollama immediately cancels an in-progress generation.

## Agentic NL-to-SQL

The LangGraph workflow performs schema discovery, SQL generation through the
local Ollama HTTP API, deterministic SQLGlot validation, one bounded correction
attempt and read-only PostgreSQL execution.

The default approved schema is `analytics`, containing curated aggregate
marts created by this repository's dbt project:

- `analytics.mart_readmission_kpis`
- `analytics.mart_readmission_by_age`
- `analytics.mart_readmission_by_gender`
- `analytics.mart_readmission_by_race`
- `analytics.mart_readmission_by_length_of_stay`

Patient-level staging views are created separately in `analytics_staging`
and are not available to the NL-to-SQL database role. Demographic and other
aggregate marts suppress groups with fewer than 30 encounters.

The validator rejects non-SELECT statements, multiple statements,
schema-qualified references outside the approved schema, tables outside the
allowlist, SELECT INTO, row-locking clauses and unapproved SQL functions.
Execution uses the dedicated `healthcare_nl2sql_reader` database role, a
read-only transaction, a five-second statement timeout, a 500-row cap and a
fixed analytics search path. The role has SELECT privileges only on the
curated aggregate schema. The API endpoint also requires an authenticated
admin or analyst role.

NL-to-SQL remains disabled by default. A separately approved deployment
uses the dedicated healthcare_query login and restricted reader role.
See [API security](api_security.md) for optional configuration and permission
verification. The API never falls back to an administrative connection.

## RAG ingestion and retrieval

RAG is optional. The API requires the existing AI image dependencies and an
approved, already cached embedding model. The default is
`sentence-transformers/all-MiniLM-L6-v2` (384 dimensions). Initialization
uses local files only and fails with HTTP 503 when the cache is missing.
The optional reranker also requires a local cache. No model is downloaded
by the RAG request path. A different embedding dimension requires a reviewed
database migration and re-embedding.

The pipeline supports approved TXT, Markdown and PDF files, chunks text into
approximately 450-word windows with 60-word overlap, embeds locally, and stores
metadata and vectors in PostgreSQL/pgvector. PDF ingestion extracts embedded
text. Ingestion is a separate privileged operator action. Do not ingest patient
records or unapproved content.

Retrieval combines cosine similarity with PostgreSQL full-text search using
reciprocal-rank fusion. An optional local CrossEncoder reranks candidates.
The `rag-v2` contract requests Ollama JSON-schema generation and validates
the response locally. Each included excerpt receives a request-local ID
C1–C5. The server resolves cited IDs to actual source names and chunk indexes.
Answered responses require valid citations. An insufficient-evidence response
with no citations returns a fixed application message and no citations with
HTTP 200. Any generated abstention text is discarded. Citations on an abstention
are rejected. Invalid JSON, unknown IDs and malformed answers return HTTP 502.
Validation failures log only an application-controlled reason, without prompts
or generated text. Inference timeout remains
HTTP 504. The public answer and citations fields remain compatible.

Reference excerpts and questions are untrusted data. Citation validation
establishes source membership, not factual entailment. Human review remains
necessary, especially for prompt injection and unsupported claims.

### Deployment after approval

Review `docs/knowledge/platform_reference.md` before any separate ingestion
approval. It is not ingested automatically. Confirm the existing API image
configuration includes AI and model-serving dependencies and that the
`huggingface_cache` volume already contains the approved embedding model.
Keep NL-to-SQL disabled. Preserve the current secret files and volumes.

After separate approval, from the project root run

```bash
INSTALL_AI=true INSTALL_MODEL_SERVING=true docker compose build api
docker compose up -d --no-deps --force-recreate api
```

The API is briefly unavailable. Check readiness and authenticate through
Streamlit. Test one supported question and one unrelated question. Verify
citations for the former and HTTP 200 with no citations for the latter.
Do not infer that source membership proves the answer is supported. Retain
the prior API image and release for rollback. If validation fails, restore
the prior approved image and recreate only the API, preserving volumes.
Do not trigger ingestion, pull models or enable NL-to-SQL as part of deployment.

## Evaluation before claiming quality

The offline cases in `evaluation/llm_cases.json` contain reference questions,
expected source names and synthetic aggregate results. The scorer reads
recorded responses without contacting a model or database.

```bash
python scripts/score_llm_evaluation.py --responses path/to/recorded-responses.json
```

The response JSON has `rag` and `analytics` objects keyed by case ID.
Each RAG entry supplies `answer_correct` and `citations_supported` booleans
from human review and a `sources` list of source names. Each analytics entry
supplies a `rows` list of result objects. Analytics comparisons use exact
values and ignore row order. Missing responses count as unsuccessful.
The synthetic aggregate fixture is for evaluating result matching and does
not establish accuracy on the source dataset.

The application resolves answer citation markers against the chunks supplied
to the model. A valid marker establishes source membership. Human review
remains necessary to determine whether the passage supports the claim.

Prompts are versioned in `app/prompts.py`. Ollama telemetry (prompt tokens,
completion tokens and model duration when reported by the runtime) is returned
with responses and logged without recording user question text. Request-level
latency is also logged by FastAPI. Local inference has no per-token API bill,
but CPU/GPU time and memory remain operational costs.

Create a versioned golden set of business questions, expected SQL/results and
approved knowledge answers before claiming quality. Track SQL execution
accuracy, SQL validity, schema-compliance, tool selection, retry rate, RAG
Recall@K, Precision@K, MRR, answer faithfulness, groundedness, answer relevance,
P50/P95 latency, model memory use and tokens/request. Evaluate embedding and
reranker choices against the same golden set. These evaluations are planned
validation work; do not imply quality scores exist until the evaluation suite
has actually been run. No clinical diagnosis or
treatment recommendations are in scope.

## Deployment boundary

The standard ECS API image contains the agent framework but not the heavy
sentence-transformers/PyTorch stack or a hosted LLM. Cloud NL-to-SQL/RAG remains
disabled until a separately sized inference strategy is configured. Local
Ollama/RAG development remains independent of AWS charges.
