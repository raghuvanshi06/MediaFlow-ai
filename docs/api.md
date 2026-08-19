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

## News

```
GET  /api/v1/news                    ?category&since&q&cursor&limit
GET  /api/v1/news/{id}
POST /api/v1/news/ingest             202 { job_id }   manual refresh
GET  /api/v1/sources
POST /api/v1/sources
PATCH  /api/v1/sources/{id}
DELETE /api/v1/sources/{id}
```

## Opportunities

```
GET  /api/v1/opportunities           ?status&min_score&sort&cursor&limit
GET  /api/v1/opportunities/top       ?limit=10        dashboard
GET  /api/v1/opportunities/{id}      full breakdown, reasons, estimate bands
POST /api/v1/opportunities/rescore   202 { job_id }
POST /api/v1/opportunities/{id}/dismiss
```

## Packages

```
POST   /api/v1/packages              { opportunity_id | headline, format }
                                     -> 202 { package_id, job_id }
                                     Creates the package immediately so the
                                     workspace can be opened while it fills.
GET    /api/v1/packages              ?q&status&starred&from&to&cursor   history
GET    /api/v1/packages/{id}         package + all current artifacts
PATCH  /api/v1/packages/{id}         headline, notes, starred
DELETE /api/v1/packages/{id}         soft delete
```

## Artifacts

```
GET  /api/v1/packages/{id}/artifacts/{kind}
GET  /api/v1/packages/{id}/artifacts/{kind}/versions
PUT  /api/v1/packages/{id}/artifacts/{kind}       user edit -> new version
POST /api/v1/packages/{id}/artifacts/{kind}/regenerate
     { instructions? }  -> 202 { job_id }
```

`kind` is one of `research | script | thumbnail | seo | upload_time`.

Regeneration affects **only the named artifact**. It never re-runs the
package.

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

## Export

```
GET /api/v1/packages/{id}/export?format=json
GET /api/v1/packages/{id}/export?format=markdown
GET /api/v1/packages/{id}/export?format=txt
```

Returns the file with a `Content-Disposition` header. PDF is out of V1 scope
and is only added if it does not delay the core.

## Debug

```
GET /api/v1/ai/runs                  ?agent&status&cursor
GET /api/v1/ai/runs/{id}             full raw request and response
```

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
| `AI_INVALID_OUTPUT` | 422 | yes, once |
| `NEWS_FETCH_FAILED` | 502 | yes |
| `JOB_FAILED` | 500 | depends on the underlying cause |
| `INTERNAL_ERROR` | 500 | no |
