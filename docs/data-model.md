# Data model

*Implemented in Phase 2. `news_items.external_id` added in Phase 6;
`opportunity` and `analyzing_opportunity` enum members added in Phase 10;
opportunity prediction bands added in Phase 12.*

SQLite via SQLAlchemy 2.0 async, migrated with Alembic. See
[decisions/0001-sqlite-for-v1.md](decisions/0001-sqlite-for-v1.md).

## Conventions

- **IDs:** ULID stored as `TEXT(26)` — sortable by creation time, no
  coordination needed.
- **Timestamps:** always UTC, `DateTime(timezone=True)`, named `created_at` /
  `updated_at`.
- **Soft delete:** `deleted_at`, on `packages` and `news_items` only.
  Everything else is hard-deleted.
- **JSON columns:** used only for genuinely schemaless payloads, and every one
  has a Pydantic model that validates it on read and on write.
- **Enums:** stored as `TEXT`, validated in Python by a `StrEnum`.
  SQLAlchemy does not emit a CHECK constraint by default, so adding an
  enum member needs no migration — only a schema change would.
- **Portability:** no SQLite-specific SQL leaks into services. Search uses
  plain `LIKE`, which is portable and sufficient at this volume; FTS5 or
  `tsvector` arrive only when the row count justifies them.

## V1 model set — eight tables

Deliberately small. A separate story-cluster table, a scoring-profile table,
and prediction/publication/analytics tables were all considered and cut: their
V1 function is served by columns on the models below, and adding them before
there is analytics data to justify them would be building V2.

```
sources ──< news_items ──< opportunities ──< packages ──< artifacts ──< artifact_versions

jobs      (referenced by packages and artifacts, not owned by them)
ai_runs   (audit ledger; referenced by artifact_versions)
```

### `sources`
Configured news feeds.

`id · name · kind (rss|newsapi|manual) · url · category · weight · enabled ·
last_fetched_at · last_status · last_error · created_at · updated_at`

`weight` is a trust multiplier consumed by the scoring engine.

### `news_items`
One row per ingested article. Deduplication and clustering metadata live here
rather than in a separate story table.

`id · source_id → sources · external_id · url · canonical_url · url_hash · title · summary ·
content · author · image_url · language · category · published_at ·
ingested_at · title_fingerprint · cluster_key · mention_count · source_count ·
freshness_score · trend_score · raw (JSON) · deleted_at · created_at`

- `UNIQUE (source_id, external_id)` and `UNIQUE (source_id, url_hash)` are
  the deduplication guarantees, strongest first. NULL external ids do not
  collide, so the first constraint only binds providers that supply one.
- `title_fingerprint` (normalised, sorted token hash) catches cross-source
  reprints; `cluster_key` groups them. Matching is exact on the fingerprint,
  within a 72-hour window; no fuzzy or vector similarity yet.
  `mention_count` and `source_count` are maintained across the cluster at
  ingestion time.

### `opportunities`
A scored, actionable candidate. All values are produced by the deterministic
scoring engine — never by an LLM.

`id · news_item_id → news_items (UNIQUE) · profile_version · opportunity_score ·
subscriber_score · urgency · confidence · competition · competition_verdict ·
viral_probability · predicted_views_p10/p50/p90 ·
predicted_subscribers_p10/predicted_subscribers/_p90 ·
predicted_ctr_p10/predicted_ctr/_p90 ·
predicted_watch_time_p10/predicted_watch_time_sec/_p90 · upload_window_start ·
upload_window_end · reasons (JSON) · features (JSON) · status · computed_at ·
expires_at · created_at · updated_at`

- `UNIQUE (news_item_id)` — exactly one authoritative row per story.
- Every estimate is a band. The `p50` columns keep their original names.
- `features` is the frozen, deterministically extracted feature snapshot
  the score was computed from, retained so any score can be audited or
  recomputed. It is **not** AI-extracted.
- `profile_version` records which weighting produced the score.
- `status`: `new | shortlisted | generating | packaged | dismissed | expired`.

### `packages`
A content package.

`id · opportunity_id → opportunities (nullable) · news_item_id (nullable) ·
headline · format · status · job_id → jobs · starred · notes · deleted_at ·
created_at · updated_at`

- `opportunity_id` is nullable so a package can be started from a manually
  entered headline.
- `status`: `queued | researching | analyzing_opportunity | writing_script |
  creating_thumbnail | generating_seo | calculating_upload_time |
  completed | partial | failed`. These are exactly the states the frontend
  displays. `partial` means research succeeded but a later stage failed.

### `artifacts`
One row per section of a package. The extensibility hinge.

`id · package_id → packages (cascade) · kind · status · current_version_id →
artifact_versions · error (JSON) · created_at · updated_at`

- `UNIQUE (package_id, kind)`.
- `kind`: `research | opportunity | script | thumbnail | seo | upload_time`.
  Every future
  capability — transcript, captions, voiceover, B-roll, edit plan — is a new
  kind with a new Pydantic schema and **no migration**.
- `error` holds the structured failure for this section alone, which is what
  makes a `partial` package usable and per-section retry possible.

### `artifact_versions`
Immutable history. Never updated in place.

`id · artifact_id → artifacts (cascade) · version · payload (JSON) ·
schema_version · source (ai|user) · agent_name · ai_run_id → ai_runs ·
created_at`

- `UNIQUE (artifact_id, version)`.
- Editing a field writes a new version with `source = 'user'`; regenerating
  writes one with `source = 'ai'`. This gives edit history, provenance, and
  regenerate-and-compare at no extra cost.

### `jobs`
In-process, database-backed queue.

`id · type · status · priority · payload (JSON) · result (JSON) · progress ·
progress_note · stage · attempts · max_attempts · error (JSON) ·
scheduled_for · locked_at · locked_by · started_at · finished_at ·
idempotency_key (unique) · correlation_id · created_at · updated_at`

- `status`: `queued | running | succeeded | failed | cancelled`.
- `locked_at` + `JOB_LOCK_TIMEOUT_S` lets a crashed worker's jobs be reclaimed.
- `idempotency_key` stops a double-click from spending tokens twice.
- `INDEX (status, scheduled_for, priority DESC)` is the claim query.

### `ai_runs`
Audit ledger. One row per model call attempt.

`id · agent_name · provider · model · model_role · prompt_hash ·
request_payload (JSON, redacted) · response_raw (TEXT) · response_parsed
(JSON) · status · attempt_count · repair_count · error_code · error_message ·
input_tokens · output_tokens · latency_ms · job_id · correlation_id ·
created_at`

- `status`: `success | repaired | validation_failed | error | timeout`.
- `response_raw` is written **before** parsing is attempted, so a malformed
  response is always inspectable.
- Cost per package, failure rate per prompt version, and p95 latency per agent
  are all plain SQL over this table.

## Growth path

When analytics ingestion arrives, `publications` and `performance_metrics`
tables are added alongside a `predictions` table, and the prediction columns
already on `opportunities` become its seed. Nothing above is restructured.
