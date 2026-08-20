"""Deterministic feature extraction.

Turns a news item and its cluster into normalised 0..1 signals. No model is
called here and no randomness is involved: the same inputs always produce the
same features, which is what makes the whole engine reproducible.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from mediaflow.modules.opportunity.profile import (
    CategoryProfile,
    Normalisers,
    ScoringProfile,
    category_profile,
)


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


@dataclass(frozen=True, slots=True)
class StorySignals:
    """The raw inputs, gathered from the database by the service."""

    published_at: datetime
    category: str | None
    #: Distinct outlets carrying the story, from the ingestion cluster.
    source_count: int
    #: Total ingested items in the cluster.
    mention_count: int
    #: Mean Source.weight across the cluster; 1.0 is neutral trust.
    mean_source_weight: float
    #: Packages already made in this category inside the saturation window.
    recent_category_packages: int


@dataclass(frozen=True, slots=True)
class StoryFeatures:
    """Normalised signals. Every field is 0..1 except ``age_hours``."""

    age_hours: float
    recency: float
    source_authority: float
    outlet_breadth: float
    mention_volume: float
    trend_acceleration: float
    breaking: float
    competition: float
    saturation: float
    category: str | None
    category_interest: float
    category_subscriber_pull: float
    category_viral_ceiling: float
    half_life_hours: float
    source_count: int
    mention_count: int

    def as_dict(self) -> dict[str, Any]:
        """The snapshot persisted with the score, so it can be audited."""
        return {key: _rounded(value) for key, value in asdict(self).items()}


def _rounded(value: Any) -> Any:
    return round(value, 6) if isinstance(value, float) else value


def _age_hours(published_at: datetime, now: datetime) -> float:
    """Age in hours, never negative.

    Feeds do publish slightly ahead of the clock; a future timestamp is
    treated as brand new rather than producing a negative age.
    """
    return max(0.0, (now - published_at).total_seconds() / 3600)


def freshness(age_hours: float, half_life_hours: float) -> float:
    """Exponential decay: 1.0 at publication, 0.5 after one half-life.

    Decay rather than a cliff, because interest in a story fades — it does not
    expire at a fixed hour.
    """
    if half_life_hours <= 0:
        return 0.0
    return clamp(0.5 ** (age_hours / half_life_hours))


def _acceleration(mention_count: int, age_hours: float, normalisers: Normalisers) -> float:
    """Mentions per hour, normalised.

    A floor on the elapsed time stops a single mention in the first minute
    from reading as an explosive trend.
    """
    elapsed = max(age_hours, 0.5)
    return clamp((mention_count / elapsed) / normalisers.target_mentions_per_hour)


def _competition(source_count: int, normalisers: Normalisers) -> float:
    """How saturated coverage already is.

    Below the breadth target, more outlets is corroboration. Past it, every
    additional outlet is another video the viewer could watch instead.
    """
    if source_count <= normalisers.target_outlets:
        return clamp(source_count / (normalisers.saturation_outlets * 2))
    excess = source_count - normalisers.target_outlets
    span = max(1, normalisers.saturation_outlets - normalisers.target_outlets)
    return clamp(0.5 + 0.5 * (excess / span))


def _breaking(
    age_hours: float, source_count: int, acceleration: float, normalisers: Normalisers
) -> float:
    """New, corroborated and moving — all three, or it is not breaking.

    Recency alone is not breaking news; every story is new once.
    """
    within_window = age_hours * 60 <= normalisers.breaking_window_minutes
    corroborated = source_count >= normalisers.breaking_min_outlets
    if not (within_window and corroborated):
        return 0.0
    return clamp(acceleration)


def extract(
    signals: StorySignals, profile: ScoringProfile, now: datetime
) -> StoryFeatures:
    """Build the feature vector. Pure: ``now`` is supplied, never read."""
    normalisers = profile.normalisers
    category: CategoryProfile = category_profile(signals.category)

    age_hours = _age_hours(signals.published_at, now)
    acceleration = _acceleration(signals.mention_count, age_hours, normalisers)

    return StoryFeatures(
        age_hours=age_hours,
        recency=freshness(age_hours, category.half_life_hours),
        source_authority=clamp(signals.mean_source_weight / normalisers.max_source_weight),
        outlet_breadth=clamp(signals.source_count / normalisers.target_outlets),
        mention_volume=clamp(signals.mention_count / normalisers.target_mentions),
        trend_acceleration=acceleration,
        breaking=_breaking(age_hours, signals.source_count, acceleration, normalisers),
        competition=_competition(signals.source_count, normalisers),
        saturation=clamp(
            signals.recent_category_packages / normalisers.saturation_package_cap
        ),
        category=signals.category,
        category_interest=category.interest,
        category_subscriber_pull=category.subscriber_pull,
        category_viral_ceiling=category.viral_ceiling,
        half_life_hours=category.half_life_hours,
        source_count=signals.source_count,
        mention_count=signals.mention_count,
    )
