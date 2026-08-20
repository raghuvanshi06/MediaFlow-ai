# Build plan and status

Controlled, phase-by-phase build. A phase ends with checks passing; work stops
there until the next phase is authorised.

Loop: **inspect → plan → implement → test → fix → verify → stop.**

| # | Phase | Status |
| --- | --- | --- |
| 1 | Repository foundation | **Complete** |
| 2 | FastAPI foundation — app factory, config, logging, errors, `/health` | **Complete** |
| 3 | Database and models — SQLAlchemy, Alembic, the eight V1 tables | **Complete** (landed with Phase 2) |
| 4 | AI provider abstraction + Gemini + Fake + structured output | **Complete** |
| 5 | Agent execution framework + all six agents | **Complete** |
| 6 | ScriptAgent | Complete (landed with Phase 5) |
| 7 | ThumbnailAgent | Complete (landed with Phase 5) |
| 8 | SEOAgent | Complete (landed with Phase 5) |
| 9 | UploadTimeAgent | Complete (landed with Phase 5) |
| 10 | Package orchestration — jobs, stages, partial failure, regeneration | **Complete** |
| 11 | News ingestion — sources, fetch, normalise, dedup | **Complete** (built as Phase 6) |
| 12 | Opportunity scoring — deterministic engine, estimates, reasons | **Complete** |
| 13 | History — search, star, soft delete | **Complete** (landed with Phase 10) |
| 14 | Export — Markdown, PDF, DOCX, TXT, JSON | **Complete** |
| 15 | Next.js frontend — the six routes | **Complete** |
| 16 | Frontend/backend integration — generated types | Partial (BFF proxy and job polling done; types still hand-written) |
| 17 | Testing — fixtures, contract tests, end-to-end | Not started |
| 18 | Local deployment and runbook | Not started |

## Phase 1 — what was built

Repository skeleton only. No application code, no database, no agents, no
dependencies installed.

- Root `README.md`, `.gitignore`, `.env.example`
- `backend/` — `pyproject.toml` with dependencies declared plus ruff, mypy and
  pytest configuration; `src/mediaflow/` package tree with a documented
  responsibility per package; `tests/` skeleton
- `frontend/` — Next.js App Router skeleton, TypeScript strict configuration,
  Tailwind v4 with the dark design tokens, placeholder pages for all six
  routes, `.env.example`
- `docs/` — architecture, data model, API, agents, this plan, and decision
  records
- `tests/` — end-to-end scope, reserved for Phase 17

## Phase 2 — what was built

Dependencies installed and the foundation made runnable.

- `core/` — frozen `Settings` (the only module that reads the environment),
  structlog with correlation ids and secret scrubbing, the error taxonomy and
  envelope, ULID generation, an injectable clock
- `db/` — the eight V1 tables, a UTC-enforcing column type, WAL and
  foreign-key pragmas, and Alembic with an initial migration that is safe to
  re-run
- `api/` — app factory, correlation middleware, exception handlers, and the
  full `/api/v1` surface from api.md. Unbuilt routes return a typed 501 naming
  the phase that implements them, so an unbuilt route can never be mistaken
  for a bug
- `modules/system/` — `/health`, `/system/status`, `/system/config`
- `frontend/` — BFF proxy at `/api/[...path]`, a typed API client, and
  server-only backend configuration
- 38 backend tests covering configuration, ids, errors, the API contract,
  persistence and migration idempotency

## Phase 4 — what was built

The provider layer that every agent will depend on.

- `ai/types.py` — `AIRequest`, `AIResponse`, `TokenUsage`, `StructuredResult`.
  Nothing from the Google SDK crosses this boundary
- `ai/provider.py` — the `AIProvider` protocol agents import
- `ai/providers/gemini.py` — the only module importing `google.genai`; maps
  every SDK failure onto the typed taxonomy, lazily creates its client, caps
  concurrency, always sets a timeout
- `ai/providers/fake.py` — deterministic, offline, scriptable
- `ai/policies.py` — one bounded retry with jitter for the whole system;
  quota, auth, invalid-request and malformed-output failures are never retried
- `ai/ledger.py` — `ai_runs` persistence storing a prompt hash, never the
  prompt and never a key
- `ai/registry.py` + `api/deps.py` — provider built once at startup and
  injected; no singleton
- `ai/router.py` — `GET /ai/provider`, `/ai/runs`, `/ai/runs/{id}`
- 65 new tests; `pytest -m live` covers the real API opt-in

## Phase 5 — what was built

The agent execution framework, and all six agents on top of it.

- `agents/base.py` — `AgentContext`, `AgentDefinition`, `AgentRequest`,
  `AgentResult`, `AgentRunner`. An agent is data, not a subclass; the runner
  contains no agent-specific knowledge
- `agents/schemas/` — strict Pydantic contracts, one module per agent
- `agents/registry.py` — the six definitions and `get_agent()`
- `agents/router.py` — `GET /agents` plus six typed run endpoints
- `ai/prompts/` — `PromptLibrary` and seven versioned templates, rendered
  with StrictUndefined so a missing variable fails loudly
- Bounded repair loop: invalid output is returned to the model with the
  specific field errors, at most twice, then fails with `AI_INVALID_OUTPUT`
- 58 new tests; a live agent round-trip added under `pytest -m live`

Two fixes to earlier phases were required for correctness: the request-scoped
session now commits as a unit of work (writes during a request were being
rolled back at teardown), and failure ledger rows are committed immediately so
they survive the rollback of the operation they describe.

## Phase 6 — what was built

News ingestion, end to end and deterministic.

- `modules/news/sources/` — `NewsSource` protocol, `NewsAPIAdapter`,
  `FakeNewsSource`. Only the adapter knows NewsAPI exists
- `modules/news/normalize.py` — URL canonicalisation, headline
  fingerprinting, text cleaning. Rejects unusable stories with a reason
- `modules/news/repository.py` — all news SQL, including duplicate lookups
- `modules/news/service.py` — fetch, normalise, deduplicate, persist, report
- `modules/news/router.py` — real `GET /news`, `GET /news/{id}`,
  `POST /news/ingest`, `GET /sources`
- `modules/news/registry.py` — `NEWS_PROVIDER` selects the adapter
- 84 new tests; no test touches the network

One migration: `news_items.external_id` plus a unique constraint on
`(source_id, external_id)`. The column was in the original data model but was
cut in Phase 2; provider ids are the strongest deduplication signal available,
so it is needed here.

`NEWSAPI_KEY` was renamed `NEWS_API_KEY`, with the old name still accepted so
an existing `.env` keeps working.

## Phase 10 — what was built

The pipeline that turns a news item into a persisted package.

- `jobs/queue.py` — the database-backed queue, with idempotency keys,
  bounded retries and stale-lock reclamation
- `jobs/worker.py` — claims, dispatches, records; runs in-process or standalone
- `jobs/handlers/package.py` — generate and regenerate handlers
- `modules/packages/pipeline.py` — the six stages, declared as data
- `modules/packages/repository.py` — append-only artifact versioning
- `modules/packages/service.py` — creation, duplicate handling, workspace view
- `modules/packages/schemas.py` + `router.py` — the typed API
- `agents/samples.py` — schema-valid output per agent, so `AI_PROVIDER=fake`
  runs the whole pipeline offline
- 51 new tests

Two enum members were added — `PackageStatus.ANALYZING_OPPORTUNITY` and
`ArtifactKind.OPPORTUNITY` — because the pipeline now includes the
opportunity agent. Neither needed a migration: SQLAlchemy stores these as
plain `TEXT` without a CHECK constraint.

## Phase 12 — what was built

The deterministic engine that decides what is worth covering.

- `modules/opportunity/profile.py` — every constant: weights, category
  profiles, normalisers, confidence and estimate models, upload rules
- `modules/opportunity/features.py` — normalised signals, no AI
- `modules/opportunity/engine.py` — a pure function of features, baselines
  and `now`; contains no literals
- `modules/opportunity/{repository,service,schemas,router}.py`
- `modules/dashboard/` — `/dashboard/feed` and `/dashboard/stats`
- 59 new tests

One migration: six prediction-band columns on `opportunities`, plus
`UNIQUE (news_item_id)` so a story can only ever have one authoritative row.

The opportunity agent remains advisory. The workspace now shows both:
`opportunity` from the engine, `analysis` from the agent.

## Phase 14 — what was built

The Export Center: five formats over one stored package.

- `modules/exporting/document.py` — the neutral document every renderer walks
- `modules/exporting/builder.py` — package to document, reading only what is
  already stored
- `modules/exporting/renderers/` — markdown, text, json, pdf, docx
- `modules/exporting/service.py` — formats, MIME types, filenames
- Frontend export menu wired to real downloads
- 30 new tests, including structural verification of the hand-written PDF
  object graph and the DOCX package

No dependency was added. PDF and DOCX are written against their
specifications; see [architecture.md](architecture.md#export-phase-14-implemented)
for the trade-off that involves.

## Standing constraints

- Do not build V2 features. The future list in
  [architecture.md](architecture.md#10-future-expansion) is recorded so V1 does
  not foreclose it, not as a backlog.
- No authentication, billing, teams, or multi-tenancy. Ever.
- No new dependency without a concrete need.
- Do not refactor working code from an earlier phase without cause.
