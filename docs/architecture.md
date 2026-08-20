# Architecture

**Status:** source of truth for MediaFlow AI V1. Changes to this document are
deliberate decisions, not incidental.

MediaFlow AI is a private, single-user tool. No authentication, no billing, no
multi-tenancy, no organisations. It runs on one machine and is used in Chrome
at `http://127.0.0.1:3000`.

---

## 1. System shape

A **modular monolith**: one codebase, one deployment, two entrypoints.

```
Chrome (127.0.0.1:3000)
  |  same-origin /api/* only
  v
Next.js app ---- BFF proxy route (server-side) ----+
                                                   |  BACKEND_URL
                                                   |  INTERNAL_API_SECRET
                                                   v
FastAPI (127.0.0.1:8000)
  +-- api/        routers, thin: validate -> delegate -> serialise
  +-- modules/    news, opportunity, packages, exporting, system
  +-- agents/     research, script, thumbnail, seo, upload_time
  +-- ai/         AIProvider abstraction, structured runner, run ledger
  +-- jobs/       DB-backed queue and worker
  +-- db/         SQLAlchemy models, sessions, migrations
  +-- core/       config, logging, errors, ids, clock
        |                              |
        v                              v
   SQLite (WAL)                 Gemini (google-genai)
```

Why this shape:

- **Two entrypoints, one codebase** (`api`, `worker`). Asynchronous work is
  architecturally present from day one at near-zero operational cost. No
  Redis, no Celery, no broker.
- **The BFF proxy is the security boundary.** The browser never learns the
  backend address or any key.
- **Module boundaries are the seams** the system would be split along if it
  ever needed to be. Modules communicate through service interfaces and the
  database, never through another module's repositories.

---

## 2. The central design decision: judgment and arithmetic are separate

```
story --> [AI: FeatureExtractor] --> StoryFeatures
                                     (bounded scores, enums, per-feature
                                      evidence; no outcome numbers)
                                          |
                                          v
                            [Deterministic ScoringEngine]  <-- ScoringProfile
                                          |                    (versioned weights)
                                          v
                         OpportunityScore + estimates + reasons
                                          |
                                          v
                                  PredictionRecord
```

The LLM answers what LLMs are good at: is this story emotionally charged? is
it perishable or evergreen? how saturated is the coverage? Bounded values,
each with a justification.

Python does the arithmetic: a weighted composite becomes the opportunity
score, urgency comes from a freshness half-life, view estimates come from an
explicit channel baseline multiplied by feature-derived multipliers, and
confidence comes from evidence count and feature variance.

Consequences:

- Scores are **reproducible** — the same inputs always produce the same
  outputs — as well as explainable and unit-testable.
- Changing strategy means editing a versioned scoring profile, not
  re-prompting.
- **No agent is ever asked how many views something will get.**

Implemented in Phase 12 as `modules/opportunity/`. The Phase 5 opportunity
agent produces advisory analysis alongside it, never inside it.

### Honesty about predictions

With no historical performance data, a predicted view count from an LLM is a
fabricated number. So estimates are produced by the deterministic engine from
an explicit channel baseline, carried with a p10/p50/p90 band, and persisted
as prediction records. When real analytics eventually exist, those records
become the calibration set. V1 presents them as calibrated estimates; the UI
must not present them as guarantees.

---

## 3. Technology choices

| Layer | Choice | Reason |
| --- | --- | --- |
| Backend | FastAPI + Uvicorn, Python 3.12+ | Async-native; the workload is I/O-bound on Gemini. Pydantic-native. |
| Validation | Pydantic v2 | One schema serves request validation, agent output validation, and the JSON Schema sent to Gemini. Highest-leverage choice in the stack. |
| ORM | SQLAlchemy 2.0 async, typed | Portable SQLite to PostgreSQL; typed models keep the codebase typed end to end |
| Migrations | Alembic | Required once there is data worth keeping |
| Database | SQLite (WAL) | See [decisions/0001-sqlite-for-v1.md](decisions/0001-sqlite-for-v1.md) |
| AI | `google-genai` | Official SDK; native structured output via `response_schema` |
| Retries | Tenacity | Declarative per-error-class backoff rather than hand-rolled loops |
| Feeds | httpx | Async, already required; no extra HTTP dependency was added for ingestion |
| Dedup | rapidfuzz + SQLite FTS5 | Fast lexical near-duplicate detection with no vector database |
| Logging | structlog to JSON lines | Structured, correlated, greppable |
| Jobs | In-process DB-backed queue | Sufficient for one user; a protocol allows a later swap |
| Frontend | Next.js App Router + TypeScript | Route handlers provide the BFF proxy without a separate Node server |
| Styling | Tailwind CSS v4 | Design tokens declared once in CSS |
| API types | `openapi-typescript` | Frontend types are derived from the backend, never hand-written |

Deliberately excluded from V1: Redis, Celery, PostgreSQL, a vector database,
GraphQL, any auth library, any billing. Each has a stated trigger condition in
section 10.

---

## 4. Data flow

### Ingestion *(Phase 6, implemented)*

```
POST /news/ingest  or a scheduled job later
  build_news_source(settings)        newsapi | fake, one place decides
  -> source.fetch(FetchQuery)        bounded page, bounded timeout
  -> normalise each story            deterministic; no AI, no clock guessing
       reject unusable ones with a reason rather than dropping them
  -> deduplicate, strongest signal first
  -> persist, and cluster the same story across outlets
  -> IngestionResult { fetched, normalized, inserted, duplicates, failed }
```

**The source abstraction is the seam.** `NewsSource` is a Protocol; only
`sources/newsapi.py` knows NewsAPI exists, and nothing above that layer sees a
provider-specific field. A second provider is one new file.

**Normalisation invents nothing.** Whitespace is collapsed, URLs are
canonicalised (tracking parameters stripped, host lowercased, fragment and
trailing slash removed), and timestamps are converted to UTC. A story with no
usable title or no valid URL is *rejected with a reason* and counted, not
quietly discarded. The one substitution made is a missing publication time,
because the column is NOT NULL — and the substitution is recorded in `raw` so
it is never mistaken for the real thing.

**Deduplication is deterministic**, using the strongest identity available:

| Signal | Scope | Result |
| --- | --- | --- |
| Provider external id | Same outlet | Duplicate |
| Canonical URL hash | Same outlet | Duplicate |
| Headline fingerprint | Same outlet, 72h window | Duplicate |
| Headline fingerprint | *Different* outlet, 72h window | Kept, and clustered |

The fingerprint discards case, punctuation, filler words and word order, so
small wording differences collapse to one story. A second outlet carrying the
same story is corroboration rather than noise: both rows are kept, share a
`cluster_key`, and their `mention_count` and `source_count` are maintained at
ingestion. That is what trend detection reads later.

No semantic or vector similarity yet; that arrives with the volume that
justifies it, behind this same interface.

### Opportunity scoring *(Phase 12, implemented)*

```
news item + its cluster
  -> deterministic feature extraction   no AI, no randomness
  -> weighted composite x category      weights from a versioned profile
  -> scores, banded estimates, upload window, reasons
  -> one authoritative row per news item
```

**The engine is the only authority.** The Phase 5 opportunity agent stays
advisory: it explains, the engine decides. Both are persisted and they never
mix — the agent output is an artifact on a package, the engine output is a row
in `opportunities`.

Features are normalised to 0..1 before weighting, so a weight is directly
comparable to every other weight: recency (exponential decay against a
per-category half-life), source authority, outlet breadth, mention volume,
trend acceleration, and a breaking flag that requires recency *and*
corroboration *and* movement. Two penalties are subtracted: coverage
competition and historical saturation of the category.

Every constant lives in `modules/opportunity/profile.py`. `engine.py` contains
no literals, and the profile version is written to every row, so any score can
be re-derived from the weights that produced it.

**Determinism is enforced by construction.** The engine is a pure function of
(features, baselines, `now`), and `now` is supplied by the caller rather than
read. The same story and the same clock produce byte-identical output, which
is what makes the scores explainable and testable.

**Estimates are anchored, banded and capped.** Views, subscribers, CTR and
watch time are derived from the configured channel baselines multiplied within
a narrow demonstrated range — a story moves the needle, it does not make a
channel perform ten times better. Each is a low/expected/high band whose width
grows as confidence falls. A narrow band would claim precision the inputs do
not support.

Recalculation is idempotent and upserts a single row per news item. New
coverage rescores the whole cluster, because breadth and competition change
for every member at once. A dismissed or packaged opportunity keeps its status
across a rescore: numbers are recomputed, decisions are not.

### Package generation *(Phase 10, implemented)*

```
POST /packages  ->  create package (queued) + enqueue job  ->  202
                    the workspace opens immediately

worker claims the job and runs six stages in order:
  research    -> artifact     status: researching
  opportunity -> artifact     status: analyzing_opportunity
  script      -> artifact     status: writing_script
  thumbnail   -> artifact     status: creating_thumbnail
  seo         -> artifact     status: generating_seo
  uploadtime  -> artifact     status: calculating_upload_time
                              -> completed | partial | failed
```

Each stage builds a typed input from what earlier stages produced, runs it
through `AgentRunner`, and persists the validated result as a new artifact
version. Orchestration never touches the Google SDK; it only knows
`AgentRunner` and `ArtifactKind`.

**Research is the root; everything after it is isolated.** Every later stage
reads from research, so a research failure fails the package and nothing
downstream is attempted. A failure after that records its own error on its own
artifact, leaves earlier artifacts untouched, and the remaining stages still
run using whatever upstream data exists. The package ends `partial` rather
than losing a good research pass to a downstream hiccup.

A failed stage is **never** turned into a successful artifact. It has no
current version, and its error — code, message, retryable, agent, timestamp —
is on the artifact for the workspace to show.

**Idempotency** works at two levels. Enqueuing carries an idempotency key, so
a double-clicked button produces one job. And a stage whose artifact is
already `ready` is reused rather than regenerated, so re-running a pipeline
after a partial failure only pays for the stages that actually failed.

**Versions are append-only.** Regenerating a section or editing it by hand
adds a version and moves the pointer; nothing is overwritten. That is what
makes history reliable and regenerate-and-compare free.

**Provenance is complete**, and stops short of secrets:

```
package -> job -> agent + version -> ai_run (model, role, tokens, latency,
                                             raw output) -> artifact version
```

The ledger stores a prompt fingerprint, never the prompt.

### Jobs

The `jobs` table is the queue. `JobQueue` is a protocol, so replacing it with
Redis later is one implementation and no handler change. A worker claims one
job at a time, commits the claim before starting work — so a crash leaves a
reclaimable row rather than a lost job — and a lock older than
`JOB_LOCK_TIMEOUT_S` is treated as abandoned. Retries are bounded and only
scheduled for failures that could plausibly succeed on another attempt; an
exhausted quota is left failed immediately. A failed job keeps its error,
attempt count and stage, so it stays inspectable.

With `WORKER_MODE=inprocess` the worker runs as an asyncio task inside the API
process. The same code runs standalone under `WORKER_MODE=separate`.

### Export *(Phase 14, implemented)*

```
package -> build one neutral ExportDocument -> render
                                               md | txt | json | pdf | docx
```

Deciding what an export contains happens once, in the builder. Renderers only
decide how it looks, so the five formats cannot drift apart and adding a sixth
is one file.

PDF and DOCX are written against their specifications rather than added as
dependencies: a `.docx` is a ZIP of OOXML parts and `zipfile` is standard
library, and a text PDF is a small object graph over the base-14 fonts. The
trade is deliberate — PDF output is text-only and transliterates characters
outside WinAnsi. If rich layout is ever needed, `renderers/pdf.py` is the one
file to replace.

Exports read stored artifacts and never re-run an agent.

### Offline mode

`AI_PROVIDER=fake` and `NEWS_PROVIDER=fake` run the entire pipeline with no
key and no network. The fake provider is seeded at startup from
`agents/samples.py`, so it returns real schema-valid output rather than
failing every stage.

## 5. AI architecture

Agents depend on an abstraction, never on `google.genai` directly:

```
AIProvider (protocol)
 +-- GeminiProvider
 +-- FakeProvider     fixture-driven; every test uses this
```

Agents request a **model role**, never a model name:

```
MODEL_ROLE_FAST      MODEL_ROLE_QUALITY
MODEL_ROLE_CREATIVE  MODEL_ROLE_GROUNDED
```

All four currently resolve to `gemini-3.1-flash-lite`. Models are swapped
through configuration; agent code never changes.

Every agent call passes through one structured runner, which layers:

1. **Schema-constrained generation.** Pydantic model to JSON Schema to Gemini
   `response_schema`. This prevents most malformed output rather than
   repairing it.
2. **Parse and validate.** Raw text is persisted *before* parsing, always.
3. **Repair**, at most `AI_MAX_REPAIRS` times. On a validation error, return
   the specific field errors and ask for a correction. Cheaper and more
   reliable than a blind retry.
4. **Retry with backoff**, for transient errors only.
5. **Semantic validation.** Schema-valid is not the same as useful. Each agent
   asserts domain rules such as hook length, minimum fact count and tag
   limits. Failure triggers one targeted regeneration, then a clean failure.

### Error classification is not uniform

| Condition | Behaviour |
| --- | --- |
| 503, timeout, connection reset | Retry with exponential backoff and jitter |
| 429 rate limit, short-term | Retry once, honouring `Retry-After` when present |
| 429 **quota exhausted** | **Fail immediately. No retries.** `AI_QUOTA_EXCEEDED`, `retryable: false`. Retrying an exhausted quota burns time and never succeeds. |
| 400 bad request | Fail immediately; a malformed request stays malformed |
| 401 / 403 | Fail immediately and loudly; this is a configuration problem |
| Safety block | Fail immediately and surface the reason |

Also enforced: per-role timeouts, a concurrency semaphore so one package
generation cannot trip rate limits, and prompt template hashing so output
changes are traceable to prompt changes.

Every call, including every attempt, is recorded in the AI run ledger with the
raw response, token counts, latency and status. This makes cost per package
and failure rate per prompt version answerable with plain SQL.

---

## 6. Agent architecture

Agents are **pure**: input schema to validated output schema. They do not touch
the database, do not know about jobs, and never call one another. Orchestration
lives in `modules/packages/`. This is what keeps them testable with a fake
provider and no database, and composable as more are added.

| Agent | Role | Output |
| --- | --- | --- |
| ResearchAgent | GROUNDED | headline, summary, importance, timeline, key facts, people, numbers, viewer questions, sources |
| ScriptAgent | QUALITY | hook, context, main story, why it matters, future impact, CTA |
| ThumbnailAgent | CREATIVE | emotion, subject, background, text, style, colours, CTR reason, image prompt |
| SEOAgent | FAST | title, description, tags, hashtags, keywords |
| UploadTimeAgent | FAST | recommended time, confidence, reasons |

Details in [agents.md](agents.md).

---

## 7. Error handling

No raw traceback ever reaches the frontend. All errors are structured:

```json
{
  "error": {
    "code": "AI_QUOTA_EXCEEDED",
    "message": "Gemini quota has been exceeded. Try again later or switch the configured model.",
    "retryable": false,
    "correlation_id": "01J8XK..."
  }
}
```

Rules:

1. **Never swallow.** No bare `except`, no `except Exception: pass`. Enforced
   by lint rules `BLE` and `E722`.
2. **Catch narrow, at boundaries** — provider calls, feed fetches, job
   handlers. Services and agents let exceptions propagate.
3. **Log once, at the boundary**, with full context. Re-raising and re-logging
   produces duplicate noise.
4. **Isolate failure domains.** One dead feed marks that source unhealthy and
   the ingest continues. One failed agent yields a partial package.
5. **Retry only genuinely transient errors.** See the table in section 5.
6. **Fail fast at startup, never mid-generation.** Configuration is validated
   at boot.
7. **User-facing errors are actionable.** "Gemini quota exceeded, switch the
   configured model", not "An error occurred".

Every log line carries a correlation ID, so one identifier traces a request
from the browser through the proxy, the API, the job, and every model call.

---

## 8. Security

A private application still deserves competent handling of secrets.

- Secrets exist only in `.env` (backend) and `frontend/.env.local`. Neither is
  committed; `.gitignore` was written before the first commit.
- **No `NEXT_PUBLIC_*` variable holds a secret**, ever.
- The browser reaches only same-origin `/api/*`. Next proxies server-side.
- The backend binds `127.0.0.1` and is not exposed to the network.
- All request bodies are validated by Pydantic; all AI output is validated
  before persistence.
- Log processors scrub secrets before emission.
- No `os.getenv` outside `core/config.py`.

---

## 9. Frontend architecture

Server Components for page shells and initial data; Client Components for
interaction. Server state lives in one query layer; genuine UI state stays
separate.

| Route | Purpose |
| --- | --- |
| `/` | Dashboard: top opportunity, scores, estimates, news, packages, status |
| `/news` | News intelligence |
| `/opportunities` | Scored opportunity feed |
| `/workspace/[id]` | Overview, Analysis, Research, Script, Thumbnail, SEO, Upload, Export |
| `/history` | Search, open, star, delete packages |
| `/settings` | Private configuration and AI status |

Design: dark, information-dense, desktop-first, minimal motion. Tokens are
declared once in `globals.css`; no component picks its own score colours. Copy
buttons are first-class and granular — per field, per section, and whole
package — because copying is the most-used action in the workspace.

---

## 10. Future expansion

Not built in V1. Recorded so that V1 does not foreclose them.

| Later capability | Seam it plugs into |
| --- | --- |
| Transcription, captions, voiceover, B-roll, edit plans | New artifact kinds. The artifact table is kind-based and versioned, so these need **no migration**. |
| Thumbnail image generation | The thumbnail agent already emits an image prompt |
| Platform publishing | A new module behind a publisher protocol |
| Analytics ingestion | Feeds the prediction records already being written in V1 |
| Automatic learning | Replaces an identity calibrator; no agent or API change |

Infrastructure escalation triggers. **Do not act before these fire:**

- **SQLite to PostgreSQL:** concurrent writers, vector search, or access from
  another machine.
- **In-process queue to Redis/Celery:** minute-long jobs such as video
  encoding, or multiple worker machines. The queue protocol already isolates
  this.
- **Monolith to services:** only when a component needs different hardware.

Two invariants to protect as the system grows:

1. **Agents stay pure.** Input to validated output. Orchestration stays in
   pipelines.
2. **Judgment and arithmetic stay separate.** If a future agent starts
   emitting view counts directly, the calibration loop is silently destroyed.
