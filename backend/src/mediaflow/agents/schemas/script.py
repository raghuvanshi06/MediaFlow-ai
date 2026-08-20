"""ScriptAgent contract.

V1 produces a structured blueprint, not a finished script: sections the
workspace can expand and edit. Keeping sections separate is what makes
per-section regeneration possible later.
"""

from __future__ import annotations

from pydantic import Field

from mediaflow.agents.schemas.common import (
    InputSchema,
    Line,
    NonNegativeInt,
    StrictSchema,
    Text,
)


class ScriptInput(InputSchema):
    headline: Line
    summary: Text | None = None
    key_facts: list[Text] = Field(default_factory=list, max_length=15)
    angle: Text | None = None
    format: Line | None = None
    target_duration_seconds: NonNegativeInt | None = Field(default=None, le=3600)
    tone: Line | None = None


class ScriptSection(StrictSchema):
    text: Text
    target_seconds: NonNegativeInt = Field(le=3600)
    #: Why this section holds attention. Makes the structure reviewable.
    retention_note: Line | None = None


class ScriptOutput(StrictSchema):
    hook: ScriptSection = Field(description="The first seconds. Decides everything.")
    context: ScriptSection
    main_story: ScriptSection
    why_it_matters: ScriptSection
    future_impact: ScriptSection
    cta: ScriptSection

    estimated_duration_seconds: NonNegativeInt = Field(le=3600)
    #: Emitted now, consumed later. Free to produce and makes the future
    #: B-roll and on-screen-text work trivial.
    b_roll_cues: list[Line] = Field(default_factory=list, max_length=20)
    on_screen_text: list[Line] = Field(default_factory=list, max_length=20)
