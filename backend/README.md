# MediaFlow AI — backend

FastAPI modular monolith. Owns AI calls, news ingestion, opportunity scoring,
package generation, persistence, jobs, and export.

## Layout

```
src/mediaflow/
├── core/            config, logging, errors, ids, clock, pagination
├── db/              engine, sessions, ORM models, migrations
├── ai/              AIProvider abstraction, Gemini + Fake providers,
│                    structured-output runner, retry policy, run ledger
├── agents/          Research, Script, Thumbnail, SEO, UploadTime
├── modules/         news · opportunity · packages · exporting · system
├── jobs/            in-process DB-backed queue, worker, handlers
└── api/             routers, dependencies, middleware
```

## Rules that hold across the codebase

1. **Agents are pure.** Input schema → validated output schema. They never
   touch the database, jobs, or each other. Orchestration lives in
   `modules/packages/`.
2. **Judgment and arithmetic are separate.** The LLM extracts features;
   Python computes scores. No agent is ever asked to invent a view count.
   Scoring is deterministic: same inputs → same outputs.
3. **Agents depend on the provider abstraction**, never on `google.genai`
   directly, and request a model *role* rather than a model name.
4. **No `os.getenv` outside `core/config.py`.** Configuration is loaded once
   into a frozen settings object and injected.
5. **No silent failures.** No bare `except`. Every error either retries
   deliberately or surfaces as a structured error.

## Commands

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

uvicorn mediaflow.main:app --host 127.0.0.1 --port 8000 --reload

ruff check .
mypy src
pytest              # excludes tests marked `live`
```

## Tests

Tests never call the real Gemini API — `FakeProvider` serves fixtures from
`tests/fixtures/llm/`. The only exception is tests marked `live`, which are
excluded from the default run and executed manually after prompt or model
changes.
