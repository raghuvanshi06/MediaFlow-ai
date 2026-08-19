# End-to-end tests

Reserved for tests that span both services — driving Chrome against a running
frontend and backend.

Scope split:

| Location         | Covers                                             |
| ---------------- | -------------------------------------------------- |
| `backend/tests/` | Python unit, integration, contract and API tests    |
| `frontend/`      | Component tests, co-located (Phase 17)              |
| `tests/`         | Cross-service end-to-end journeys                   |

Planned E2E journeys (Phase 17), deliberately few:

1. Dashboard → open opportunity → generate package → watch job progress →
   workspace renders every section.
2. Workspace → edit a field → regenerate one artifact → confirm the other
   artifacts are untouched.
3. History → search → open a persisted package → export as Markdown.

End-to-end runs use the backend in `AI_PROVIDER=fake` mode. No test in this
repository ever calls the real Gemini API.
