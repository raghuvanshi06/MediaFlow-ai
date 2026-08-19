# AI provider and agents *(specified; implemented in Phases 4–9)*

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

### Failure handling

Retry policy is per error class, not uniform. The full table lives in
[architecture.md](architecture.md#error-classification-is-not-uniform). The
rule that matters most: **an exhausted quota fails immediately with
`AI_QUOTA_EXCEEDED` and `retryable: false`.** It is never retried.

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

---

## Agent contract

```python
class Agent[TIn: BaseModel, TOut: BaseModel](ABC):
    name: str
    output_schema: type[TOut]
    model_role: ModelRole
    prompt_template: str

    def build_context(self, data: TIn) -> dict[str, Any]: ...
    def validate_semantics(self, output: TOut) -> list[str]: ...
    async def run(self, data: TIn) -> TOut: ...
```

Agents are **pure**. They do not touch the database, do not know about jobs,
and never call one another. Orchestration lives in `modules/packages/`.

Each agent ships with: a dedicated prompt template, an input schema, an output
schema, semantic validation rules, and three fixtures — valid, invalid-schema,
and repair/failure.

---

## The five agents

### ResearchAgent — role `GROUNDED`

Input: headline, optional URL and source summary, optional angle.

Output: `headline · summary · importance · timeline[] · key_facts[] ·
important_people[] · important_numbers[] · viewer_questions[] · sources[]`

Semantic rules: at least three key facts, at least one viewer question, every
source has a URL, timeline entries are ordered.

### ScriptAgent — role `QUALITY`

Input: research output, format, target duration.

Output: `hook · context · main_story · why_it_matters · future_impact · cta`,
each with text, target seconds, and a retention note. Also `b_roll_cues[]` and
`on_screen_text[]` — unused in V1, but free to emit and they make the future
B-roll work trivial.

Semantic rules: hook non-empty and at most 25 words, every section present,
total word count within ±30% of the format target.

### ThumbnailAgent — role `CREATIVE`

Input: headline, research summary, script hook.

Output: `emotion · main_subject · background · thumbnail_text · style ·
colors[] · ctr_reason · image_prompt`

Semantic rules: thumbnail text at most five words, colours are valid hex,
`image_prompt` is non-empty. `image_prompt` is the seam for future image
generation — it is produced in V1 and simply not consumed yet.

### SEOAgent — role `FAST`

Input: headline, research summary, script hook, format.

Output: `title · alternate_titles[] · description · tags[] · hashtags[] ·
keywords[]`

Semantic rules: title at most 100 characters, 5–15 tags, no duplicate tags,
description contains at least one keyword.

### UploadTimeAgent — role `FAST`

Input: category, urgency, format, configured timezone.

Output: `recommended_time · window_start · window_end · confidence ·
reasons[] · alternates[]`

Semantic rules: the recommended time falls inside the window, confidence is
between 0 and 1, at least two reasons.

The input schema accepts an optional audience profile. It is unpopulated in
V1; when analytics exist it is filled in and the agent improves with no
signature change.

---

## Testing

**No test ever calls the real Gemini API.** `FakeProvider` returns fixtures
keyed by agent and scenario, and can be told to fail in specific ways —
quota exhausted, timeout, malformed JSON, schema-valid but semantically
invalid.

The only exception is tests marked `live`, which are excluded from the default
run and executed by hand after a prompt or model change.
