# REST API *(specified; implemented across Phases 2–14)*

Base path `/api/v1`. Bound to `127.0.0.1:8000`. No authentication — the
backend is not reachable from the network. Requests arriving through the
Next.js BFF carry `X-Internal-Secret` and `X-Request-Id`.

## Conventions

- List endpoints return `{ "items": [...], "next_cursor": "...|null" }` and
  accept `?cursor=&limit=`.
- Anything that can exceed a couple of seconds returns **202** with a job
  reference rather than blocking.
- Errors always use the structured envelope in the last section. No raw
  traceback ever reaches the client.

## System

```
GET  /api/v1/health                  liveness; no database access
GET  /api/v1/system/status           db, worker heartbeat, queue depth,
                                     last ingest, AI provider + model roles,
                                     recent AI failure rate
GET  /api/v1/system/config           effective configuration, secrets redacted
```

## News *(Phase 6)*

```
GET  /api/v1/news        ?limit&offset&source&search
                         &published_after&published_before
GET  /api/v1/news/{id}
POST /api/v1/news/ingest
GET  /api/v1/sources
```

`GET /news` returns newest publication first. `limit` is capped at 100,
`offset` must be non-negative, and `search` matches the title or summary.
Every parameter is validated; an out-of-range value is a 400, not a clamp.

```json
{ "items": [ { "id": "01J...", "title": "...", "summary": "...",
               "source": "Example Wire", "source_url": "https://...",
               "published_at": "...", "image_url": null, "author": null,
               "category": null, "language": "en", "status": "active",
               "source_count": 2, "created_at": "..." } ],
  "total": 42, "limit": 50, "offset": 0 }
```

`status` is derived (`active` / `archived`), not a stored column.
`source_count` is how many outlets are carrying the story. Deduplication
columns — `url_hash`, `title_fingerprint`, `cluster_key`, `raw` — are internal
and never returned.

`POST /news/ingest` runs a full pass synchronously and returns what it did.
The body is optional; every field is bounded and unknown fields are rejected:

```json
{ "query": "chip exports", "country": "us", "language": "en",
  "category": "technology", "page_size": 25 }
```

```json
{ "source": "newsapi", "kind": "newsapi",
  "fetched": 20, "normalized": 19, "inserted": 12,
  "duplicates": 7, "failed": 1,
  "rejections": [ { "reason": "missing_or_placeholder_title",
                    "title": null, "url": "https://..." } ],
  "inserted_ids": ["01J..."], "duration_ms": 812 }
```

Rejections are reported, never silently dropped, and the list is capped at 20
so one bad feed cannot produce an unbounded response.

`GET /sources` lists outlets, which are created automatically during
ingestion. The mutation endpoints return 501 until manual feed management is
needed.

The provider credential never appears in any response.

## Opportunities *(Phase 12)*

Every value here is produced by the **deterministic scoring engine**. No model
is called on any of these paths.

```
GET  /api/v1/opportunities        ?limit&offset&min_score&status
                                  &category&include_expired
GET  /api/v1/opportunities/top    ?limit=10
GET  /api/v1/opportunities/{id}
POST /api/v1/opportunities/rescore        { limit? }
POST /api/v1/opportunities/{id}/dismiss
```

```json
{
  "id": "01J...", "news_item_id": "01J...",
  "headline": "...", "category": "technology",

  "opportunity_score": 62.4, "subscriber_score": 48.1,
  "urgency": 71.0, "confidence": 55.0, "viral_chance": 9.2,

  "competition": 21.4,
  "competition_verdict": "LOW",
  "competition_detail": "low",

  "predicted_views":       { "low": 3021, "expected": 5330, "high": 9404 },
  "predicted_subscribers": { "low": 14,   "expected": 25,   "high": 44 },
  "predicted_ctr":         { "low": 0.031, "expected": 0.055, "high": 0.097 },
  "predicted_watch_time":  { "low": 51,   "expected": 90,   "high": 159 },

  "upload_window": { "start": "...", "end": "...",
                     "label": "Publish within the next 30 to 90 minutes" },
  "reasons": [ { "factor": "recency", "direction": "positive",
                 "contribution": 0.19, "text": "Published 1.2h ago ..." } ],
  "profile_version": "default_v1",
  "status": "new", "computed_at": "...", "expires_at": "..."
}
```

`competition_verdict` is the coarse `LOW | MEDIUM | HIGH`;
`competition_detail` is the finer five-level value stored on the row.

Every estimate is a **band**. The width is how the engine reports its own
uncertainty, and it widens as confidence falls. There is no bare point value
anywhere in this response.

Dismissing is sticky: a rescore updates numbers but never revives a decision
the user already made.

`POST /rescore` recomputes every live opportunity. It is synchronous because
it is arithmetic over rows already held — it spends no quota.

## Dashboard *(Phase 12)*

```
GET /api/v1/dashboard/feed    ?limit&min_score   ranked opportunities
GET /api/v1/dashboard/stats                      one-shot header summary
```

The feed is ranked by opportunity score, then urgency, then recency, then
confidence, with the id as a final tie-break — so identical data always
produces an identical order. Each entry carries its `rank`.

`stats` returns counts across news, opportunities, packages and jobs, the top
opportunity, the average score across the shortlist, summed estimate **bands**,
and AI provider health.

## Packages *(Phase 10)*

```
POST   /api/v1/packages          { news_item_id | headline, format?, notes?,
                                   force_regenerate? }  -> 202
GET    /api/v1/packages          ?limit&offset&q&status&starred   history
GET    /api/v1/packages/{id}     the workspace payload
GET    /api/v1/packages/{id}/status              lightweight polling
PATCH  /api/v1/packages/{id}     headline, notes, starred
DELETE /api/v1/packages/{id}     soft delete
```

Creation returns immediately so the workspace can be opened while it fills:

```json
{ "package_id": "01J...", "job_id": "01J...", "status": "queued",
  "reused": false }
```

A news item that already has a package returns **that** package with
`reused: true` rather than building a second one. `force_regenerate: true`
overrides this and builds a fresh package. Validation runs before anything is
enqueued, so an invalid request never spends quota.

### The workspace payload

`GET /packages/{id}` returns one flat object. Sections sit at the top level,
each typed and validated; `null` means the section was not generated or its
stage failed.

```json
{
  "id": "01J...", "headline": "...", "format": "youtube_long",
  "status": "completed", "starred": false,
  "news_item_id": "01J...", "notes": null,
  "created_at": "...", "updated_at": "...",

  "job": { "status": "succeeded", "stage": "completed", "progress": 1.0,
           "attempts": 1, "error": null, "result": { "stages": [...] } },
  "artifacts": [
    { "kind": "research", "status": "ready", "error": null,
      "version_count": 1,
      "provenance": { "version": 1, "source": "ai",
                      "agent_name": "research", "agent_version": "1.0.0",
                      "ai_run_id": "01J...", "created_at": "..." } }
  ],

  "research": { ... }, "analysis": { ... }, "script": { ... },
  "thumbnail": { ... }, "seo": { ... }, "upload_time": { ... }
}
```

`analysis` is the opportunity agent output — **advisory estimates, not
measured analytics**. See [agents.md](agents.md#on-the-opportunity-agent).

`status` is one of `queued · researching · analyzing_opportunity ·
writing_script · creating_thumbnail · generating_seo ·
calculating_upload_time · completed · partial · failed`.

`partial` means research succeeded but a later stage failed: every successful
section is present and usable, and the failed one carries its error.

## Artifacts

```
GET  /api/v1/packages/{id}/artifacts              status + provenance per kind
GET  /api/v1/packages/{id}/artifacts/{kind}       the current version
GET  /api/v1/packages/{id}/artifacts/{kind}/versions    full history
PUT  /api/v1/packages/{id}/artifacts/{kind}       user edit -> new version
POST /api/v1/packages/{id}/artifacts/{kind}/regenerate  -> 202
```

`kind` is one of `research | opportunity | script | thumbnail | seo |
upload_time`.

Versions are append-only. An edit or a regeneration adds a version and moves
the pointer; **no previous version is ever overwritten or deleted**. An edited
payload is validated against the section schema, so the workspace can never be
left holding something it cannot render.

Regeneration affects only the named artifact and never re-runs the package.

## Jobs

```
GET  /api/v1/jobs/{id}               status, stage, progress, error
GET  /api/v1/jobs                    ?status&type&cursor
POST /api/v1/jobs/{id}/cancel
```

`stage` maps directly to what the frontend displays:

```
queued · researching · writing_script · creating_thumbnail
       · generating_seo · calculating_upload_time · completed · failed
```

The frontend polls this endpoint while a package is generating.

## Export *(Phase 14)*

```
GET /api/v1/packages/{id}/export?format=md      Markdown
GET /api/v1/packages/{id}/export?format=pdf     PDF
GET /api/v1/packages/{id}/export?format=docx    Word
GET /api/v1/packages/{id}/export?format=txt     Plain text
GET /api/v1/packages/{id}/export?format=json    the workspace payload
```

Returns the file with a `Content-Disposition` filename such as
`mediaflow-20260820-regulator-opens-inquiry.md`. `markdown`, `word`, `text`
and `plain` are accepted as aliases; anything else is a `VALIDATION_ERROR`
listing the supported set. The default is `json`.

Every format carries the same content, because all five render one neutral
document built from the package: title page, analysis, research, script,
thumbnail, SEO, upload recommendation, and a footer.

An export **never regenerates anything**. It reads stored artifacts, so it
costs no AI quota and a failed section is reported in place rather than
silently omitted.

PDF and DOCX are written directly against their specifications rather than
pulling in a dependency — a `.docx` is a ZIP of OOXML parts, and a text PDF is
a small object graph using the base-14 fonts. PDF output is text-only, and
characters outside WinAnsi are transliterated.

## Debug

```
GET /api/v1/ai/provider              active provider, resolved role models,
                                     whether a key is configured, retry limits
GET /api/v1/ai/runs                  ?agent&limit
GET /api/v1/ai/runs/{id}             metadata plus the raw model output
```

The ledger never stores the prompt itself — only a hash, a character count and
the call parameters. See [agents.md](agents.md#what-the-ledger-stores).

Errors carry the originating `ai_run_id` where one exists, so a bad
generation can be traced to the exact model output that produced it.

## Error envelope

Every non-2xx response:

```json
{
  "error": {
    "code": "AI_QUOTA_EXCEEDED",
    "message": "Gemini quota has been exceeded. Try again later or switch the configured model.",
    "retryable": false,
    "correlation_id": "01J8XKQ2M4...",
    "details": null
  }
}
```

| Code | HTTP | Retryable |
| --- | --- | --- |
| `VALIDATION_ERROR` | 400 | no |
| `NOT_FOUND` | 404 | no |
| `CONFLICT` | 409 | no |
| `AI_QUOTA_EXCEEDED` | 429 | **no** — retrying an exhausted quota never succeeds |
| `AI_RATE_LIMITED` | 429 | yes |
| `AI_TIMEOUT` | 504 | yes |
| `AI_UNAVAILABLE` | 503 | yes |
| `AI_AUTH_ERROR` | 502 | no — configuration problem |
| `AI_SAFETY_BLOCKED` | 422 | no |
| `AI_INVALID_OUTPUT` | 422 | by the repair loop only, never by the transport |
| `AI_INVALID_REQUEST` | 400 | no — a malformed request stays malformed |
| `NEWS_FETCH_FAILED` | 502 | yes |
| `NEWS_SOURCE_NOT_CONFIGURED` | 503 | no — set NEWS_API_KEY |
| `NEWS_SOURCE_UNAVAILABLE` | 503 | yes |
| `NEWS_INVALID_RESPONSE` | 502 | no — the same request parses the same way |
| `JOB_FAILED` | 500 | depends on the underlying cause |
| `INTERNAL_ERROR` | 500 | no |
