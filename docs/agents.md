# AI provider and agents

*Provider layer implemented in Phase 4; the agent framework and all six agents in Phase 5.*

## Provider abstraction

```
AIProvider (Protocol)
 ├── GeminiProvider    google-genai
 └── FakeProvider      fixture-driven; used by every test
```

```python
class AIProvider(Protocol):
    name: str
    async def generate_structured[T: BaseModel](
        self, request: AIRequest, schema: type[T]
    ) -> StructuredResult[T]: ...
```

`AIRequest` carries a system prompt, user content, a **model role**,
temperature, max output tokens and a timeout. It never carries a model name.

### Model roles

| Role | Used by | Configured as |
| --- | --- | --- |
| `FAST` | feature extraction, SEO, upload time | `MODEL_ROLE_FAST` |
| `QUALITY` | script | `MODEL_ROLE_QUALITY` |
| `CREATIVE` | thumbnail | `MODEL_ROLE_CREATIVE` |
| `GROUNDED` | research | `MODEL_ROLE_GROUNDED` |

All four currently resolve to `gemini-3.1-flash-lite`. Changing a model is an
environment change. **Agent code never names a model.**

Adding a second provider later means one new file under `ai/providers/` and no
change to any agent.

Selection is configuration-driven: `AI_PROVIDER=gemini|fake`. The provider is
built once at startup and injected. Nothing constructs a provider itself, and
there is no module-level singleton, so a test supplies its own instance by
overriding one dependency.

`AI_PROVIDER=fake` is a supported production setting, not only a test hook: it
runs the whole application offline without spending quota.

A missing `GEMINI_API_KEY` does **not** stop the application booting. It logs a
warning, and the first AI call fails with `CONFIGURATION_ERROR` naming the
variable. This keeps news, history and export usable while AI is unconfigured.

### Failure handling

Retry policy is per error class, not uniform. The full table lives in
[architecture.md](architecture.md#error-classification-is-not-uniform). Two
rules matter most:

**An exhausted quota fails immediately** with `AI_QUOTA_EXCEEDED` and
`retryable: false`. Quota exhaustion and short-term rate limiting both arrive
as HTTP 429, so they are separated by inspecting the message for quota
markers. Getting this wrong means burning time on a call that cannot succeed.

**Malformed output is not retried by the transport.** `AI_INVALID_OUTPUT` is
flagged retryable so the repair loop can retry it *with corrective feedback*;
re-sending an identical prompt would only reproduce the same bad output while
spending quota. The retry predicate therefore lists retryable exception types
explicitly rather than trusting the `retryable` flag alone.

| Failure | Retried? |
| --- | --- |
| 429 rate limited, 504/timeout, 5xx | yes, bounded exponential backoff with jitter |
| 429 quota exhausted | **no** |
| 401 / 403 | no |
| 400 / 404 invalid request or unknown model | no |
| Safety block | no |
| Malformed or schema-violating output | no, at transport level |

Attempts are bounded by `AI_MAX_RETRIES` (attempts = retries + 1). A
concurrency semaphore caps simultaneous calls at `AI_MAX_CONCURRENCY` so one
package generation cannot trip rate limits. Every call carries a timeout.

### Structured runner

Every agent call goes through one path:

```
schema-constrained generation → persist raw → parse → validate
    → repair once on schema failure
    → retry with backoff on transient failure
    → semantic validation
    → record ai_run
```

Raw model text is persisted before parsing is attempted, so a malformed
response is always inspectable afterwards.

### What the ledger stores

Every call, successful or failed, becomes one `ai_runs` row: agent, provider,
model, role, status, attempt and repair counts, token usage, latency, error
code, correlation id, and the raw response (capped, and only when
`AI_LOG_RAW_RESPONSES=true`).

It deliberately does **not** store the prompt. Only a SHA-256 fingerprint plus
a character count and the call parameters are kept — enough to tell whether two
calls were identical, without holding the text or risking a credential reaching
the database. No API key is ever written.

Inspect it with `GET /api/v1/ai/runs` and `GET /api/v1/ai/runs/{id}`.

---

## Agent execution framework

An agent is **data**, not a subclass. `AgentRunner` contains no knowledge of
any particular agent, so adding one means adding a definition and a prompt
template — nothing else changes.

```python
AgentDefinition(
    name, description, role, system_prompt, prompt_template,
    input_schema, output_schema, version,
    temperature, max_repair_attempts, requires_grounding,
)
```

### Lifecycle

```
AgentRequest
  -> render prompt template (Jinja2, StrictUndefined, deterministic)
  -> AIRequest (role, system prompt, agent name, temperature)
  -> provider.generate_structured(request, output_schema)
  -> Pydantic validation
       valid   -> record success -> AgentResult
       invalid -> record failure -> repair with corrective feedback
  -> AgentResult(output, provider, model, transport_attempts,
                 repair_attempts, latency_ms, usage, ai_run_ids)
```

Agents are pure: no database access, no knowledge of jobs, no calls to each
other. Nothing under `agents/` imports the Google SDK.

### The repair loop

Malformed output is a different failure from a rate limit, and it is fixed
differently. The transport retry inside the provider re-sends an identical
request; that cannot fix output the model got wrong. The repair loop sends a
*new* request containing:

- the original task prompt,
- the model's own rejected response,
- the specific field-level validation errors,
- an instruction to fix only those fields and return the corrected object.

```
attempt 0  -> invalid  -> repair 1 -> invalid -> repair 2 -> invalid
                                                          -> AI_INVALID_OUTPUT
```

Bounded twice over: `max_repair_attempts` defaults to **2**, and a hard
ceiling of 3 is enforced on both the definition and any per-call override, so
no configuration can produce an unbounded loop. Every attempt — including
each failure — is a row in the ledger, and their ids come back on the result.

### Prompts

Prompt templates live in `ai/prompts/templates/*.j2`. They are files, never
database rows. Rendering uses `StrictUndefined`, so a missing variable raises
instead of silently producing a blank section, and identical inputs always
render byte-identical text. `PromptLibrary.source_hash()` fingerprints the
template so a change in output quality can be traced to the prompt edit that
caused it.

Each prompt states the task, the input context, the output requirements, and
the rules. The system instruction lives on the definition and states the
shared rule once: never invent a fact, a source, a name or a number; say so
instead.

---

## The six agents

| Agent | Role | Output | Notes |
| --- | --- | --- | --- |
| `research` | GROUNDED | `ResearchOutput` | Refuses to invent sources; sets `sources_unavailable` instead |
| `opportunity` | FAST | `OpportunityOutput` | Estimates with bands, never guarantees |
| `script` | CREATIVE | `ScriptOutput` | A six-section blueprint, not a finished script |
| `thumbnail` | CREATIVE | `ThumbnailOutput` | A specification plus an `image_prompt`; no image |
| `seo` | FAST | `SEOOutput` | Duplicate tags rejected as keyword stuffing |
| `upload_recommendation` | FAST | `UploadRecommendationOutput` | States that it has no channel analytics |

### On the opportunity agent

`OpportunityOutput` carries `predicted_views`, `predicted_subscribers`,
`predicted_ctr` and `predicted_watch_time`. These are **language-model
estimates**, and the schema is built to keep that visible: view and subscriber
figures are low/expected/high bands rather than single numbers, and
`estimate_basis` forces the model to state what it derived them from.

This does not replace the deterministic scoring engine. **As of Phase 12 that
engine exists** and is the authority for every number persisted to the
`opportunities` table; this agent supplies advisory analysis and the reasoning
that explains a score. The architecture invariant stands: what gets stored as
a score is computed, not generated.

The two coexist by design. The workspace shows `opportunity` — the engine's
scores — beside `analysis`, the agent's reasoning. Nothing reads a number out
of `analysis`.

As of Phase 10 the agent runs as a pipeline stage and its output is persisted
as an **artifact**, surfaced in the workspace as `analysis`. That is
deliberate: an artifact is a generated document, and treating it as one keeps
it clearly separate from the `opportunities` table, which stays empty until a
deterministic engine fills it. Nothing downstream reads these figures as
measured analytics — only `urgency` is consumed, and only as a hint to the
upload-time agent.

### On the upload-time agent

There are no channel analytics yet. The prompt says so explicitly, the
`basis` field records what the recommendation was actually derived from, and
the input schema already accepts an `AudienceProfile` that stays empty in V1 —
so when analytics arrive the agent improves with no signature change.

---

## Testing


**No test ever calls the real Gemini API.** `FakeProvider` returns fixtures
keyed by agent and scenario, and can be told to fail in specific ways —
quota exhausted, timeout, malformed JSON, schema-valid but semantically
invalid.

`FakeProvider` is deterministic: the same request produces the same output on
every run, derived from a hash when no fixture is registered. At startup with
`AI_PROVIDER=fake` it is seeded from `agents/samples.py`, which holds one
schema-valid output per agent — so offline mode runs the real pipeline instead
of failing every stage. It can also be
scripted — `queue_failure(error, agent_name=..., times=2)` makes a call fail
twice and then succeed, which is how retry behaviour is tested.

The Gemini provider is covered by mocked-SDK tests that open no socket and need
no key: error mapping for every status, retry and no-retry paths, safety
blocks, structured output, and timeout configuration.

The only exception is tests marked `live`, which are excluded from the default
run and executed by hand after a prompt or model change:

```powershell
.\.venv\Scripts\python.exe -m pytest -m live
```

Without `GEMINI_API_KEY` those tests skip cleanly rather than failing, so the
normal suite never consumes quota.
