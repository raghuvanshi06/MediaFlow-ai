"""Scoring constants.

Every number the engine uses lives here. Nothing in ``engine.py`` contains a
literal, so tuning strategy means editing a profile rather than editing logic
— and the profile version is recorded on every row, so any score can be
explained by the weights that produced it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum

DEFAULT_PROFILE_VERSION = "default_v1"


class Factor(StrEnum):
    """The deterministic signals the engine scores on.

    All are normalised to 0..1 before weighting, so a weight is directly
    comparable to every other weight.
    """

    RECENCY = "recency"
    SOURCE_AUTHORITY = "source_authority"
    OUTLET_BREADTH = "outlet_breadth"
    MENTION_VOLUME = "mention_volume"
    TREND_ACCELERATION = "trend_acceleration"
    BREAKING = "breaking"
    #: Penalties. Held as positive 0..1 values and subtracted by the engine,
    #: so a "high" penalty always means "worse", never the reverse.
    COMPETITION = "competition"
    SATURATION = "saturation"


@dataclass(frozen=True, slots=True)
class FactorWeights:
    """One weight vector. Positive factors add, penalties subtract."""

    recency: float
    source_authority: float
    outlet_breadth: float
    mention_volume: float
    trend_acceleration: float
    breaking: float
    competition_penalty: float
    saturation_penalty: float

    def positive_total(self) -> float:
        """Used to normalise the composite back onto a 0..1 scale."""
        return (
            self.recency
            + self.source_authority
            + self.outlet_breadth
            + self.mention_volume
            + self.trend_acceleration
            + self.breaking
        )


@dataclass(frozen=True, slots=True)
class CategoryProfile:
    """How a category behaves, rather than one blunt multiplier.

    ``half_life_hours`` is what actually separates categories: a geopolitics
    story is stale in hours, a science explainer still works next week.
    """

    interest: float = 1.0
    subscriber_pull: float = 1.0
    viral_ceiling: float = 0.25
    half_life_hours: float = 12.0


#: Matched case-insensitively against the news item category, by substring, so
#: "tech", "technology" and "Tech Policy" all land on the same profile.
CATEGORY_PROFILES: dict[str, CategoryProfile] = {
    "ai": CategoryProfile(1.30, 1.35, 0.40, 18.0),
    "technology": CategoryProfile(1.20, 1.20, 0.32, 16.0),
    "startup": CategoryProfile(1.05, 1.15, 0.28, 20.0),
    "finance": CategoryProfile(1.15, 1.05, 0.26, 10.0),
    "business": CategoryProfile(1.05, 1.00, 0.22, 12.0),
    "geopolitics": CategoryProfile(1.25, 1.10, 0.35, 8.0),
    "government": CategoryProfile(1.00, 0.95, 0.20, 10.0),
    "science": CategoryProfile(1.10, 1.25, 0.30, 36.0),
    "sports": CategoryProfile(0.95, 0.80, 0.30, 6.0),
    "entertainment": CategoryProfile(0.90, 0.75, 0.34, 8.0),
}

DEFAULT_CATEGORY = CategoryProfile()


@dataclass(frozen=True, slots=True)
class Normalisers:
    """What counts as "a lot" for each raw signal.

    Each raw count is divided by its target and clamped to 1, so the engine
    never has to know what a raw mention count means.
    """

    #: Outlets carrying the story before breadth is considered maximal.
    target_outlets: int = 6
    #: Outlets beyond which coverage is saturated rather than corroborated.
    saturation_outlets: int = 14
    target_mentions: int = 10
    #: Mentions per hour that counts as fully accelerating.
    target_mentions_per_hour: float = 2.5
    #: Source.weight is a trust multiplier around 1.0; this caps it.
    max_source_weight: float = 2.0
    #: A story younger than this, with real velocity, is breaking.
    breaking_window_minutes: int = 90
    breaking_min_outlets: int = 2
    #: Packages already made in this category recently, before it feels stale.
    saturation_package_window_days: int = 7
    saturation_package_cap: int = 5


@dataclass(frozen=True, slots=True)
class EstimateModel:
    """Turns a score into an audience estimate anchored to real baselines.

    The multiplier range is deliberately narrow. A story cannot make a channel
    perform ten times better than it does; it moves the needle within a band
    the channel has actually demonstrated.
    """

    views_floor_multiplier: float = 0.45
    views_ceiling_multiplier: float = 2.60
    ctr_floor_multiplier: float = 0.80
    ctr_ceiling_multiplier: float = 1.35
    watch_floor_multiplier: float = 0.85
    watch_ceiling_multiplier: float = 1.20
    #: Subscribers gained per view, at a neutral subscriber score.
    base_subscriber_conversion: float = 0.006
    subscriber_conversion_range: float = 0.9
    #: Band half-width at zero confidence, shrinking towards this at full
    #: confidence. Uncertainty is expressed as spread, never hidden.
    band_width_at_zero_confidence: float = 2.20
    band_width_at_full_confidence: float = 1.25


@dataclass(frozen=True, slots=True)
class UploadWindowRule:
    """Urgency threshold -> when to publish."""

    min_urgency: float
    start_minutes: int
    end_minutes: int
    label: str


#: Evaluated top down; the first rule whose threshold is met wins.
UPLOAD_WINDOW_RULES: tuple[UploadWindowRule, ...] = (
    UploadWindowRule(85.0, 0, 120, "Publish immediately — this decays fast"),
    UploadWindowRule(60.0, 30, 90, "Publish within the next 30 to 90 minutes"),
    UploadWindowRule(35.0, 120, 480, "Publish today, within 2 to 8 hours"),
    UploadWindowRule(0.0, 360, 1440, "Evergreen — publish within 6 to 24 hours"),
)


@dataclass(frozen=True, slots=True)
class ConfidenceModel:
    """How much the engine trusts its own numbers.

    Confidence rises with corroboration and falls when a story is so new that
    almost nothing is known about it yet.
    """

    base: float = 0.20
    per_outlet: float = 0.09
    per_mention: float = 0.025
    authority_weight: float = 0.18
    known_category_bonus: float = 0.08
    #: A story younger than this has thin evidence regardless of velocity.
    thin_evidence_minutes: int = 30
    thin_evidence_penalty: float = 0.15
    ceiling: float = 0.92


@dataclass(frozen=True, slots=True)
class UrgencyBlend:
    """How fast a story stops being worth covering at all.

    Decay dominates; the breaking signal sharpens it. Components should sum
    to 1.0 so urgency stays on a 0..1 scale before scaling.
    """

    recency: float = 0.75
    breaking: float = 0.25


@dataclass(frozen=True, slots=True)
class ViralBlend:
    """What outsized reach correlates with, before the category ceiling."""

    trend_acceleration: float = 0.55
    outlet_breadth: float = 0.25
    breaking: float = 0.20


@dataclass(frozen=True, slots=True)
class ScoringProfile:
    """A complete, versioned strategy."""

    version: str = DEFAULT_PROFILE_VERSION
    opportunity_weights: FactorWeights = field(
        default_factory=lambda: FactorWeights(
            recency=0.22,
            source_authority=0.14,
            outlet_breadth=0.18,
            mention_volume=0.10,
            trend_acceleration=0.20,
            breaking=0.16,
            competition_penalty=0.22,
            saturation_penalty=0.14,
        )
    )
    #: Subscribers come from depth, not speed: authority and category pull
    #: matter more here, raw velocity much less.
    subscriber_weights: FactorWeights = field(
        default_factory=lambda: FactorWeights(
            recency=0.10,
            source_authority=0.24,
            outlet_breadth=0.14,
            mention_volume=0.08,
            trend_acceleration=0.10,
            breaking=0.06,
            competition_penalty=0.26,
            saturation_penalty=0.18,
        )
    )
    urgency_blend: UrgencyBlend = field(default_factory=UrgencyBlend)
    viral_blend: ViralBlend = field(default_factory=ViralBlend)
    normalisers: Normalisers = field(default_factory=Normalisers)
    estimates: EstimateModel = field(default_factory=EstimateModel)
    confidence: ConfidenceModel = field(default_factory=ConfidenceModel)
    #: Competition score above these maps to the coarser verdicts.
    competition_bands: tuple[float, float, float, float] = (15.0, 35.0, 60.0, 80.0)
    #: How long a computed score stays meaningful, as a multiple of half-life.
    expiry_half_lives: float = 3.0
    #: Viral chance never reaches certainty; the ceiling keeps it honest.
    viral_ceiling_scale: float = 0.9


DEFAULT_PROFILE = ScoringProfile()

PROFILES: dict[str, ScoringProfile] = {DEFAULT_PROFILE_VERSION: DEFAULT_PROFILE}


def get_profile(version: str) -> ScoringProfile:
    """Resolve a profile by name, falling back to the default."""
    return PROFILES.get(version, DEFAULT_PROFILE)


#: Tokens shorter than this only match a profile name exactly, so "ai" never
#: matches inside an unrelated word.
MIN_PREFIX_MATCH = 4


def category_profile(category: str | None) -> CategoryProfile:
    """Match a free-text category onto a profile.

    Feeds report "Tech", "technology" and "Tech Policy" for the same thing, so
    matching is per word and prefix-based rather than whole-string. Iteration
    order is the declaration order above, which keeps the result deterministic
    when a category could plausibly match two profiles.
    """
    if not category:
        return DEFAULT_CATEGORY

    lowered = category.strip().lower()
    exact = CATEGORY_PROFILES.get(lowered)
    if exact is not None:
        return exact

    tokens = [token for token in re.split(r"[^a-z0-9]+", lowered) if token]
    for token in tokens:
        for name, profile in CATEGORY_PROFILES.items():
            if token == name:
                return profile
            if len(token) >= MIN_PREFIX_MATCH and (
                name.startswith(token) or token.startswith(name)
            ):
                return profile
    return DEFAULT_CATEGORY
