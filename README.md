# MediaFlow AI

A private, single-user content intelligence and production platform.

MediaFlow AI turns news into complete content packages: it discovers stories,
scores them as content opportunities, and generates research, a script, a
thumbnail concept, an SEO package, and an upload-time recommendation — all
persisted, editable, and exportable.

This is **not** a SaaS product. There is no authentication, no signup, no
billing, no multi-tenancy. It runs on one machine and is used in Chrome at
`http://127.0.0.1:3000`.

---

## Workflow

```
NEWS → OPPORTUNITY ANALYSIS → RESEARCH → SCRIPT → THUMBNAIL CONCEPT
     → SEO/TITLES → UPLOAD TIME → WORKSPACE → HISTORY / EXPORT
```

---

## Repository layout

```
mediaflow-ai/
├── backend/          FastAPI application — owns AI calls, ingestion,
│                     scoring, generation, persistence, jobs, export
├── frontend/         Next.js App Router UI + BFF proxy to the backend
├── docs/             Architecture, data model, API, agents, phase plan
├── tests/            Cross-cutting end-to-end tests (see tests/README.md)
├── .env.example      Backend configuration template
└── .gitignore
```

Python unit and integration tests live in `backend/tests/` alongside the
package they exercise. The root `tests/` directory is reserved for
end-to-end tests that span both services.

---

## Stack

| Layer     | Choice                                             |
| --------- | -------------------------------------------------- |
| Backend   | FastAPI, Python 3.12+, Pydantic v2, SQLAlchemy 2.0 |
| Database  | SQLite (WAL) — portable to PostgreSQL later        |
| AI        | Google Gemini via `google-genai`, behind a provider abstraction |
| Jobs      | In-process, database-backed queue                  |
| Frontend  | Next.js (App Router), TypeScript, Tailwind CSS     |

Full reasoning: [`docs/architecture.md`](docs/architecture.md).

---

## Setup

Prerequisites: Python 3.12+, Node.js 20+.

On this machine Python is invoked with the `py` launcher (the bare `python`
command resolves to the Microsoft Store stub).

### 1. Configuration

```powershell
Copy-Item .env.example .env
Copy-Item frontend/.env.example frontend/.env.local
```

Then fill in `GEMINI_API_KEY` and set `INTERNAL_API_SECRET` to the same random
value in both files.

### 2. Backend

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
uvicorn mediaflow.main:app --host 127.0.0.1 --port 8000 --reload
```

### 3. Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open <http://127.0.0.1:3000> in Chrome.

> Dependencies are declared but not installed as of Phase 1. The commands
> above become live as the corresponding phases land.

---

## Checks

```powershell
# backend
cd backend; ruff check .; mypy src; pytest

# frontend
cd frontend; npm run typecheck; npm run lint; npm run build
```

---

## Security

- All secrets live in `.env` (backend) and `frontend/.env.local`. Neither is
  committed.
- No `NEXT_PUBLIC_*` variable ever holds a secret.
- The browser talks only to the Next.js app; Next proxies to FastAPI
  server-side, so the backend address and keys never reach the client.
- The backend binds `127.0.0.1` and is not exposed to the network.

---

## Build status

Built in controlled phases. Current progress: [`docs/phases.md`](docs/phases.md).
