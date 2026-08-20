"""OpportunityAgent contract.

Every number here is an **estimate produced by a language model**, carried
with its reasoning. The deterministic scoring engine (Phase 12) remains the
authority for what is persisted to the ``opportunities`` table; this agent's
output is advisory analysis that feeds and explains it.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from mediaflow.agents.schemas.common import (
    InputSchema,
    Line,
    NonNegativeInt,
    Probability,
    Ratio,
    Score,
    StrictSchema,
    Text,
)


class RecommendedAction(StrEnum):
    COVER_NOW = "cover_now"
    COVER_SOON = "cover_soon"
    MONITOR = "monitor"
    SKIP = "skip"


class CompetitionVerdict(StrEnum):
    WIDE_OPEN = "wide_open"
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
    SATURATED = "saturated"


class ChannelContext(InputSchema):
    """What the channel actually does, so estimates are anchored to it.

    Without this the model has no baseline and its numbers mean nothing, so
    the caller is expected to supply the configured channel baselines.
    """

    niche: Line | None = None
    baseline_views: NonNegativeInt | None = None
    baseline_ctr: Ratio | None = None
    baseline_avg_view_duration_sec: NonNegativeInt | None = None
    subscriber_count: NonNegativeInt | None = None


class OpportunityInput(InputSchema):
    headline: Line
    summary: Text | None = None
    category: Line | None = None
    #: How old the story is. Drives urgency more than anything else.
    hours_since_published: float | None = Field(default=None, ge=0)
    #: How many distinct outlets are covering it, if known.
    source_count: NonNegativeInt | None = None
    channel: ChannelContext | None = None
    format: Line | None = None


class OpportunityReason(StrictSchema):
    factor: Line
    direction: Line = Field(description="positive, negative or neutral.")
    explanation: Text


class UploadWindow(StrictSchema):
    starts_in_hours: float = Field(ge=0, le=336)
    ends_in_hours: float = Field(ge=0, le=336)
    rationale: Text


class ViewEstimate(StrictSchema):
    """A band, never a bare number.

    A single figure reads as a prediction. The spread is what communicates
    how uncertain the estimate actually is.
    """

    low: NonNegativeInt
    expected: NonNegativeInt
    high: NonNegativeInt


class OpportunityOutput(StrictSchema):
    headline: Line
    opportunity_score: Score
    subscriber_score: Score
    urgency: Score
    confidence: Score
    action: RecommendedAction
    upload_window: UploadWindow
    reasons: list[OpportunityReason] = Field(min_length=1, max_length=8)

    predicted_views: ViewEstimate
    predicted_subscribers: ViewEstimate
    predicted_ctr: Ratio = Field(description="Estimated click-through rate, 0-1.")
    predicted_watch_time: NonNegativeInt = Field(
        description="Estimated average view duration in seconds."
    )
    viral_chance: Probability
    competition_verdict: CompetitionVerdict

    #: The model states its own basis so a weak estimate is visible as weak.
    estimate_basis: Text = Field(
        description="What the estimates were derived from and their limits."
    )
