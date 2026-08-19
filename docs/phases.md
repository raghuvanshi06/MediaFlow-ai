# Build plan and status

Controlled, phase-by-phase build. A phase ends with checks passing; work stops
there until the next phase is authorised.

Loop: **inspect → plan → implement → test → fix → verify → stop.**

| # | Phase | Status |
| --- | --- | --- |
| 1 | Repository foundation | **Complete** |
| 2 | FastAPI foundation — app factory, config, logging, errors, `/health` | Not started |
| 3 | Database and models — SQLAlchemy, Alembic, the eight V1 tables | Not started |
| 4 | AI provider abstraction + Gemini + Fake + structured runner | Not started |
| 5 | ResearchAgent | Not started |
| 6 | ScriptAgent | Not started |
| 7 | ThumbnailAgent | Not started |
| 8 | SEOAgent | Not started |
| 9 | UploadTimeAgent | Not started |
| 10 | Package orchestration — jobs, stages, partial failure, regeneration | Not started |
| 11 | News ingestion — sources, fetch, normalise, dedup, freshness | Not started |
| 12 | Opportunity scoring — deterministic engine, estimates, reasons | Not started |
| 13 | History — search, star, soft delete | Not started |
| 14 | Export — JSON, Markdown, TXT | Not started |
| 15 | Next.js frontend — the six routes | Not started |
| 16 | Frontend/backend integration — BFF proxy, generated types, job polling | Not started |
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

## Standing constraints

- Do not build V2 features. The future list in
  [architecture.md](architecture.md#10-future-expansion) is recorded so V1 does
  not foreclose it, not as a backlog.
- No authentication, billing, teams, or multi-tenancy. Ever.
- No new dependency without a concrete need.
- Do not refactor working code from an earlier phase without cause.
