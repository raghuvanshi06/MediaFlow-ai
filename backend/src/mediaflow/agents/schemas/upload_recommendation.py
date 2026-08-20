"""UploadRecommendationAgent contract.

No real channel analytics exist yet. The prompt says so, and
``basis`` records what the recommendation was actually derived from, so a
guess is never mistaken for a data-backed answer.
"""

from __future__ import annotations

from pydantic import Field

from mediaflow.agents.schemas.common import (
    InputSchema,
    Line,
    NonNegativeInt,
    Score,
    StrictSchema,
    Text,
)


class AudienceProfile(InputSchema):
    """Unpopulated in V1.

    Present so that when analytics arrive the agent improves without any
    signature change.
    """

    primary_timezone: Line | None = None
    peak_hours_local: list[NonNegativeInt] = Field(default_factory=list, max_length=24)
    top_countries: list[Line] = Field(default_factory=list, max_length=10)


class UploadRecommendationInput(InputSchema):
    headline: Line
    category: Line | None = None
    #: 0-100. A perishable story overrides any audience-habit reasoning.
    urgency: Score | None = None
    format: Line | None = None
    timezone: Line = Field(description="IANA timezone the creator publishes from.")
    audience: AudienceProfile | None = None


class UploadAlternate(StrictSchema):
    recommended_time: Line
    why: Text


class UploadRecommendationOutput(StrictSchema):
    #: Local time in the supplied timezone, e.g. "Tuesday 18:30 IST".
    recommended_time: Line
    window_start: Line
    window_end: Line
    confidence: Score
    reasons: list[Text] = Field(min_length=2, max_length=6)
    alternates: list[UploadAlternate] = Field(default_factory=list, max_length=3)
    basis: Text = Field(
        description="What this was derived from, and whether real analytics were used."
    )
