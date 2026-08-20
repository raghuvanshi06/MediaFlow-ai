"""The deterministic opportunity engine.

This is the **authoritative** source for every opportunity number in the
system. The Phase 5 opportunity agent remains advisory: it explains, this
decides. No model is called here, and the only external input is ``now``,
which the caller supplies — so the same story and the same clock always
produce byte-identical output.

Estimates are bands, never points. The width of a band is how the engine
communicates how little it knows, and it widens as confidence falls.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from mediaflow.db.models import CompetitionVerdict
from mediaflow.modules.opportunity.features import StoryFeatures, clamp
from mediaflow.modules.opportunity.profile import (
    UPLOAD_WINDOW_RULES,
    FactorWeights,
    ScoringProfile,
)


class CompetitionBand(StrEnum):
    """The coarse verdict the API reports."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


#: The stored five-level verdict collapsed onto the three the API reports.
_VERDICT_TO_BAND: dict[CompetitionVerdict, CompetitionBand] = {
    CompetitionVerdict.WIDE_OPEN: CompetitionBand.LOW,
    CompetitionVerdict.LOW: CompetitionBand.LOW,
    CompetitionVerdict.MODERATE: CompetitionBand.MEDIUM,
    CompetitionVerdict.HIGH: CompetitionBand.HIGH,
    CompetitionVerdict.SATURATED: CompetitionBand.HIGH,
}


@dataclass(frozen=True, slots=True)
class Band:
    """A low/expected/high estimate. Never a bare number."""

    low: float
    expected: float
    high: float

    def as_ints(self) -> tuple[int, int, int]:
        return round(self.low), round(self.expected), round(self.high)

    def as_dict(self) -> dict[str, float]:
        return {"low": self.low, "expected": self.expected, "high": self.high}


@dataclass(frozen=True, slots=True)
class Reason:
    """One humanised contribution to the score."""

    factor: str
    direction: str
    contribution: float
    text: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "factor": self.factor,
            "direction": self.direction,
            "contribution": round(self.contribution, 4),
            "text": self.text,
        }


@dataclass(frozen=True, slots=True)
class UploadWindow:
    start: datetime
    end: datetime
    label: str


@dataclass(frozen=True, slots=True)
class OpportunityScore:
    """The engine's complete verdict on one story."""

    profile_version: str
    opportunity_score: float
    subscriber_score: float
    urgency: float
    confidence: float
    viral_chance: float
    competition: float
    competition_verdict: CompetitionVerdict
    competition_band: CompetitionBand
    predicted_views: Band
    predicted_subscribers: Band
    predicted_ctr: Band
    predicted_watch_time: Band
    upload_window: UploadWindow
    reasons: list[Reason]
    features: StoryFeatures
    computed_at: datetime
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class ChannelBaselines:
    """What the channel actually does today.

    Estimates are anchored to these. Without a real baseline every predicted
    number would be invented, which is the failure mode this engine exists to
    avoid.
    """

    views: int
    ctr: float
    avg_view_duration_sec: int


def _weighted(features: StoryFeatures, weights: FactorWeights) -> float:
    """Composite of the positive factors, minus the penalties, on 0..1.

    Normalised by the positive weight total so the result stays comparable
    when a profile is retuned.
    """
    positive = (
        weights.recency * features.recency
        + weights.source_authority * features.source_authority
        + weights.outlet_breadth * features.outlet_breadth
        + weights.mention_volume * features.mention_volume
        + weights.trend_acceleration * features.trend_acceleration
        + weights.breaking * features.breaking
    )
    penalties = (
        weights.competition_penalty * features.competition
        + weights.saturation_penalty * features.saturation
    )
    total = weights.positive_total()
    if total <= 0:  # pragma: no cover - a profile with no positive weight
        return 0.0
    return clamp((positive - penalties) / total)


def _competition_verdict(
    competition_score: float, profile: ScoringProfile
) -> CompetitionVerdict:
    wide_open, low, moderate, high = profile.competition_bands
    if competition_score < wide_open:
        return CompetitionVerdict.WIDE_OPEN
    if competition_score < low:
        return CompetitionVerdict.LOW
    if competition_score < moderate:
        return CompetitionVerdict.MODERATE
    if competition_score < high:
        return CompetitionVerdict.HIGH
    return CompetitionVerdict.SATURATED


def _confidence(features: StoryFeatures, profile: ScoringProfile) -> float:
    """How much corroboration stands behind the score."""
    model = profile.confidence
    value = (
        model.base
        + model.per_outlet * features.source_count
        + model.per_mention * features.mention_count
        + model.authority_weight * features.source_authority
    )
    if features.category:
        value += model.known_category_bonus
    if features.age_hours * 60 < model.thin_evidence_minutes:
        # Almost nothing is known yet, however fast it is moving.
        value -= model.thin_evidence_penalty
    return clamp(value, 0.0, model.ceiling)


def _band(expected: float, confidence: float, profile: ScoringProfile) -> Band:
    """Spread an estimate according to how confident the engine is.

    Low confidence produces a wide band. That is the point: a narrow band
    claims precision the inputs do not support.
    """
    model = profile.estimates
    width = model.band_width_at_zero_confidence - confidence * (
        model.band_width_at_zero_confidence - model.band_width_at_full_confidence
    )
    return Band(low=expected / width, expected=expected, high=expected * width)


def _scaled(score: float, floor: float, ceiling: float) -> float:
    """Map a 0..100 score onto a multiplier between floor and ceiling."""
    return floor + (ceiling - floor) * (score / 100.0)


def _upload_window(urgency: float, now: datetime) -> UploadWindow:
    for rule in UPLOAD_WINDOW_RULES:
        if urgency >= rule.min_urgency:
            return UploadWindow(
                start=now + timedelta(minutes=rule.start_minutes),
                end=now + timedelta(minutes=rule.end_minutes),
                label=rule.label,
            )
    raise AssertionError("UPLOAD_WINDOW_RULES must end with a zero threshold")


def _reasons(features: StoryFeatures, weights: FactorWeights) -> list[Reason]:
    """The factors that actually moved the score, largest effect first.

    Penalties are included: a score is only trustworthy if it also explains
    what argued against it.
    """
    contributions: list[Reason] = [
        Reason(
            "recency",
            "positive",
            weights.recency * features.recency,
            f"Published {features.age_hours:.1f}h ago against a "
            f"{features.half_life_hours:.0f}h half-life for this category.",
        ),
        Reason(
            "outlet_breadth",
            "positive",
            weights.outlet_breadth * features.outlet_breadth,
            f"{features.source_count} outlet(s) carrying the story.",
        ),
        Reason(
            "trend_acceleration",
            "positive",
            weights.trend_acceleration * features.trend_acceleration,
            f"{features.mention_count} mention(s) accumulated so far.",
        ),
        Reason(
            "source_authority",
            "positive",
            weights.source_authority * features.source_authority,
            "Weighted trust of the outlets reporting it.",
        ),
        Reason(
            "mention_volume",
            "positive",
            weights.mention_volume * features.mention_volume,
            "Total volume of coverage ingested.",
        ),
        Reason(
            "breaking",
            "positive",
            weights.breaking * features.breaking,
            "New, corroborated and still accelerating."
            if features.breaking > 0
            else "Not breaking: too old, too thin, or not moving.",
        ),
        Reason(
            "competition",
            "negative",
            -weights.competition_penalty * features.competition,
            f"Coverage saturation from {features.source_count} outlet(s).",
        ),
        Reason(
            "saturation",
            "negative",
            -weights.saturation_penalty * features.saturation,
            "Recent packages already made in this category.",
        ),
    ]
    return sorted(contributions, key=lambda reason: abs(reason.contribution), reverse=True)


class OpportunityEngine:
    """Scores a story. Stateless, pure, and free of magic numbers."""

    def __init__(self, profile: ScoringProfile) -> None:
        self._profile = profile

    @property
    def profile(self) -> ScoringProfile:
        return self._profile

    def score(
        self, features: StoryFeatures, baselines: ChannelBaselines, now: datetime
    ) -> OpportunityScore:
        profile = self._profile
        estimates = profile.estimates

        # --- headline scores, all 0..100 ---
        raw_opportunity = _weighted(features, profile.opportunity_weights)
        opportunity_score = clamp(
            raw_opportunity * features.category_interest, 0.0, 1.0
        ) * 100

        raw_subscriber = _weighted(features, profile.subscriber_weights)
        subscriber_score = (
            clamp(raw_subscriber * features.category_subscriber_pull, 0.0, 1.0) * 100
        )

        # Urgency is decay plus the breaking signal: how fast this stops
        # being worth covering at all.
        urgency_blend = profile.urgency_blend
        urgency = (
            clamp(
                features.recency * urgency_blend.recency
                + features.breaking * urgency_blend.breaking
            )
            * 100
        )

        confidence = _confidence(features, profile)

        # Viral chance is capped by category. Nothing here approaches
        # certainty, because nothing about virality is certain.
        viral_blend = profile.viral_blend
        viral_chance = (
            clamp(
                features.trend_acceleration * viral_blend.trend_acceleration
                + features.outlet_breadth * viral_blend.outlet_breadth
                + features.breaking * viral_blend.breaking
            )
            * features.category_viral_ceiling
            * profile.viral_ceiling_scale
            * 100
        )

        competition_score = features.competition * 100
        verdict = _competition_verdict(competition_score, profile)

        # --- estimates, anchored to the channel's own numbers ---
        views_expected = baselines.views * _scaled(
            opportunity_score,
            estimates.views_floor_multiplier,
            estimates.views_ceiling_multiplier,
        )
        predicted_views = _band(views_expected, confidence, profile)

        conversion = estimates.base_subscriber_conversion * (
            1.0
            + estimates.subscriber_conversion_range * ((subscriber_score - 50.0) / 50.0)
        )
        predicted_subscribers = _band(
            views_expected * max(0.0, conversion), confidence, profile
        )

        predicted_ctr = _band(
            baselines.ctr
            * _scaled(
                opportunity_score,
                estimates.ctr_floor_multiplier,
                estimates.ctr_ceiling_multiplier,
            ),
            confidence,
            profile,
        )

        predicted_watch_time = _band(
            baselines.avg_view_duration_sec
            * _scaled(
                subscriber_score,
                estimates.watch_floor_multiplier,
                estimates.watch_ceiling_multiplier,
            ),
            confidence,
            profile,
        )

        return OpportunityScore(
            profile_version=profile.version,
            opportunity_score=round(opportunity_score, 2),
            subscriber_score=round(subscriber_score, 2),
            urgency=round(urgency, 2),
            confidence=round(confidence * 100, 2),
            viral_chance=round(viral_chance, 2),
            competition=round(competition_score, 2),
            competition_verdict=verdict,
            competition_band=_VERDICT_TO_BAND[verdict],
            predicted_views=predicted_views,
            predicted_subscribers=predicted_subscribers,
            predicted_ctr=predicted_ctr,
            predicted_watch_time=predicted_watch_time,
            upload_window=_upload_window(urgency, now),
            reasons=_reasons(features, profile.opportunity_weights),
            features=features,
            computed_at=now,
            expires_at=now
            + timedelta(hours=features.half_life_hours * profile.expiry_half_lives),
        )
