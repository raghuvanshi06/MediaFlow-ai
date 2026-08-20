"""The deterministic scoring engine.

No database, no provider, no clock: every test supplies its own ``now``, so
these assert the arithmetic itself rather than anything incidental.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from mediaflow.db.models import CompetitionVerdict
from mediaflow.modules.opportunity.engine import (
    ChannelBaselines,
    CompetitionBand,
    OpportunityEngine,
    OpportunityScore,
)
from mediaflow.modules.opportunity.features import StorySignals, extract, freshness
from mediaflow.modules.opportunity.profile import (
    DEFAULT_PROFILE,
    category_profile,
)

NOW = datetime(2026, 8, 20, 12, 0, tzinfo=UTC)
BASELINES = ChannelBaselines(views=5000, ctr=0.05, avg_view_duration_sec=90)


def signals(
    *,
    age_hours: float = 4.0,
    category: str | None = "technology",
    source_count: int = 3,
    mention_count: int = 5,
    mean_source_weight: float = 1.0,
    recent_category_packages: int = 0,
) -> StorySignals:
    return StorySignals(
        published_at=NOW - timedelta(hours=age_hours),
        category=category,
        source_count=source_count,
        mention_count=mention_count,
        mean_source_weight=mean_source_weight,
        recent_category_packages=recent_category_packages,
    )


def score(**kwargs: object) -> OpportunityScore:
    features = extract(signals(**kwargs), DEFAULT_PROFILE, NOW)  # type: ignore[arg-type]
    return OpportunityEngine(DEFAULT_PROFILE).score(features, BASELINES, NOW)


# --- determinism ------------------------------------------------------------


def test_identical_inputs_produce_identical_output() -> None:
    """The whole point of the engine: reproducible scores."""
    first, second = score(), score()
    assert first.opportunity_score == second.opportunity_score
    assert first.subscriber_score == second.subscriber_score
    assert first.urgency == second.urgency
    assert first.confidence == second.confidence
    assert first.viral_chance == second.viral_chance
    assert first.predicted_views.as_dict() == second.predicted_views.as_dict()
    assert first.upload_window.start == second.upload_window.start


def test_all_scores_stay_within_zero_to_one_hundred() -> None:
    extremes = [
        {"age_hours": 0.0, "source_count": 50, "mention_count": 500},
        {"age_hours": 5000.0, "source_count": 0, "mention_count": 0},
        {"source_count": 40, "recent_category_packages": 99},
        {"mean_source_weight": 10.0, "category": "ai"},
    ]
    for case in extremes:
        result = score(**case)
        for value in (
            result.opportunity_score,
            result.subscriber_score,
            result.urgency,
            result.confidence,
            result.viral_chance,
            result.competition,
        ):
            assert 0.0 <= value <= 100.0, (case, value)


# --- individual factors -----------------------------------------------------


def test_freshness_halves_at_one_half_life() -> None:
    assert freshness(0, 12) == pytest.approx(1.0)
    assert freshness(12, 12) == pytest.approx(0.5)
    assert freshness(24, 12) == pytest.approx(0.25)


def test_recency_raises_the_score_and_age_lowers_it() -> None:
    fresh = score(age_hours=0.5)
    stale = score(age_hours=72)
    assert fresh.opportunity_score > stale.opportunity_score
    assert fresh.urgency > stale.urgency


def test_a_future_timestamp_is_treated_as_brand_new_not_negative() -> None:
    """Feeds do publish ahead of the clock."""
    result = score(age_hours=-5)
    assert result.features.age_hours == 0.0
    assert result.urgency > 0


def test_more_outlets_raise_the_score_until_they_become_competition() -> None:
    lonely = score(source_count=1)
    corroborated = score(source_count=5)
    saturated = score(source_count=20)

    assert corroborated.opportunity_score > lonely.opportunity_score
    # Past the breadth target every extra outlet is a rival video.
    assert saturated.opportunity_score < corroborated.opportunity_score
    assert saturated.competition > corroborated.competition


def test_mention_volume_and_acceleration_both_contribute() -> None:
    quiet = score(mention_count=1)
    busy = score(mention_count=30)
    assert busy.opportunity_score > quiet.opportunity_score
    assert busy.features.trend_acceleration > quiet.features.trend_acceleration


def test_source_authority_raises_the_subscriber_score_most() -> None:
    """Subscribers come from depth; authority weighs heaviest there."""
    weak = score(mean_source_weight=0.5)
    strong = score(mean_source_weight=2.0)
    assert strong.subscriber_score > weak.subscriber_score
    subscriber_gap = strong.subscriber_score - weak.subscriber_score
    opportunity_gap = strong.opportunity_score - weak.opportunity_score
    assert subscriber_gap > opportunity_gap


def test_historical_saturation_penalises_a_repeated_category() -> None:
    first = score(recent_category_packages=0)
    tenth = score(recent_category_packages=10)
    assert tenth.opportunity_score < first.opportunity_score
    assert tenth.features.saturation == 1.0


def test_breaking_requires_recency_corroboration_and_movement() -> None:
    """Every story is new once; that alone is not breaking."""
    assert score(age_hours=0.3, source_count=4, mention_count=12).features.breaking > 0
    # Too old.
    assert score(age_hours=6, source_count=4, mention_count=12).features.breaking == 0
    # Only one outlet.
    assert score(age_hours=0.3, source_count=1, mention_count=12).features.breaking == 0


def test_the_breaking_bonus_raises_urgency() -> None:
    breaking = score(age_hours=0.3, source_count=4, mention_count=15)
    ordinary = score(age_hours=0.3, source_count=1, mention_count=1)
    assert breaking.urgency > ordinary.urgency


# --- categories -------------------------------------------------------------


def test_category_multipliers_change_the_score() -> None:
    ai_story = score(category="ai")
    entertainment = score(category="entertainment")
    assert ai_story.opportunity_score > entertainment.opportunity_score


def test_category_half_lives_control_how_fast_a_story_decays() -> None:
    """Geopolitics is stale in hours; science still works next week."""
    assert category_profile("geopolitics").half_life_hours < category_profile(
        "science"
    ).half_life_hours

    aged = 24.0
    assert score(category="geopolitics", age_hours=aged).urgency < score(
        category="science", age_hours=aged
    ).urgency


@pytest.mark.parametrize(
    ("supplied", "expected"),
    [("Technology", "technology"), ("tech policy", "technology"), ("AI", "ai")],
)
def test_categories_are_matched_case_insensitively_and_loosely(
    supplied: str, expected: str
) -> None:
    from mediaflow.modules.opportunity.profile import CATEGORY_PROFILES

    assert category_profile(supplied) == CATEGORY_PROFILES[expected]


def test_an_unknown_category_falls_back_to_neutral() -> None:
    from mediaflow.modules.opportunity.profile import DEFAULT_CATEGORY

    assert category_profile("underwater basket weaving") == DEFAULT_CATEGORY
    assert category_profile(None) == DEFAULT_CATEGORY


# --- competition ------------------------------------------------------------


@pytest.mark.parametrize(
    ("source_count", "band"),
    [
        (1, CompetitionBand.LOW),
        (3, CompetitionBand.LOW),
        (20, CompetitionBand.HIGH),
    ],
)
def test_competition_verdict_follows_coverage(
    source_count: int, band: CompetitionBand
) -> None:
    assert score(source_count=source_count).competition_band is band


def test_the_stored_verdict_is_finer_than_the_reported_band() -> None:
    """The API reports three levels; the row keeps five."""
    saturated = score(source_count=30)
    assert saturated.competition_verdict is CompetitionVerdict.SATURATED
    assert saturated.competition_band is CompetitionBand.HIGH


# --- confidence and bands ---------------------------------------------------


def test_confidence_rises_with_corroboration() -> None:
    thin = score(source_count=1, mention_count=1)
    corroborated = score(source_count=8, mention_count=25)
    assert corroborated.confidence > thin.confidence


def test_a_very_new_story_is_penalised_for_thin_evidence() -> None:
    """Speed is not knowledge."""
    minutes_old = score(age_hours=0.1, source_count=3, mention_count=4)
    hours_old = score(age_hours=3, source_count=3, mention_count=4)
    assert minutes_old.confidence < hours_old.confidence


def test_lower_confidence_produces_a_wider_band() -> None:
    """The spread is how uncertainty is communicated."""
    thin = score(source_count=1, mention_count=1)
    corroborated = score(source_count=9, mention_count=30)

    def spread(band_result: OpportunityScore) -> float:
        views = band_result.predicted_views
        return (views.high - views.low) / views.expected

    assert spread(thin) > spread(corroborated)


def test_every_band_is_ordered_low_expected_high() -> None:
    result = score()
    for band in (
        result.predicted_views,
        result.predicted_subscribers,
        result.predicted_ctr,
        result.predicted_watch_time,
    ):
        assert band.low <= band.expected <= band.high


def test_estimates_are_anchored_to_the_channel_baselines() -> None:
    """A story moves the needle within a demonstrated range, not beyond it."""
    best = score(age_hours=0.2, source_count=5, mention_count=40, category="ai")
    worst = score(age_hours=400, source_count=1, mention_count=1)

    ceiling = BASELINES.views * DEFAULT_PROFILE.estimates.views_ceiling_multiplier
    floor = BASELINES.views * DEFAULT_PROFILE.estimates.views_floor_multiplier
    assert floor <= worst.predicted_views.expected <= ceiling
    assert floor <= best.predicted_views.expected <= ceiling
    assert best.predicted_views.expected > worst.predicted_views.expected


def test_ctr_and_watch_time_stay_in_plausible_ranges() -> None:
    result = score(age_hours=0.2, source_count=5, mention_count=40, category="ai")
    assert 0 < result.predicted_ctr.expected < 0.5
    assert 0 < result.predicted_watch_time.expected < 600


def test_viral_chance_is_capped_by_category_and_never_certain() -> None:
    extreme = score(age_hours=0.2, source_count=6, mention_count=200, category="ai")
    assert extreme.viral_chance < 40.0


# --- upload window ----------------------------------------------------------


def test_a_breaking_story_is_published_immediately() -> None:
    result = score(age_hours=0.2, source_count=5, mention_count=30, category="ai")
    assert result.urgency >= 85
    assert result.upload_window.start == NOW
    assert "immediately" in result.upload_window.label.lower()


def test_an_old_story_gets_an_evergreen_window() -> None:
    result = score(age_hours=200, category="science")
    assert result.upload_window.start == NOW + timedelta(hours=6)
    assert result.upload_window.end == NOW + timedelta(hours=24)
    assert "evergreen" in result.upload_window.label.lower()


def test_the_window_always_carries_both_a_timestamp_and_a_sentence() -> None:
    result = score()
    assert result.upload_window.start <= result.upload_window.end
    assert result.upload_window.label


def test_expiry_follows_the_category_half_life() -> None:
    quick = score(category="geopolitics")
    slow = score(category="science")
    assert quick.expires_at < slow.expires_at


# --- reasons ----------------------------------------------------------------


def test_reasons_explain_the_score_including_what_argued_against_it() -> None:
    result = score(source_count=25, recent_category_packages=8)
    factors = {reason.factor for reason in result.reasons}
    assert {"recency", "outlet_breadth", "competition", "saturation"} <= factors

    negatives = [reason for reason in result.reasons if reason.direction == "negative"]
    assert negatives
    assert all(reason.contribution <= 0 for reason in negatives)


def test_reasons_are_ordered_by_how_much_they_moved_the_score() -> None:
    contributions = [abs(reason.contribution) for reason in score().reasons]
    assert contributions == sorted(contributions, reverse=True)


def test_the_feature_snapshot_is_persisted_for_audit() -> None:
    snapshot = score().features.as_dict()
    assert snapshot["source_count"] == 3
    assert 0.0 <= snapshot["recency"] <= 1.0
    assert snapshot["half_life_hours"] > 0


# --- profile ----------------------------------------------------------------


def test_the_profile_version_is_recorded_on_every_score() -> None:
    assert score().profile_version == DEFAULT_PROFILE.version


def test_retuning_weights_changes_the_score_without_touching_logic() -> None:
    """Strategy lives in the profile; the engine holds no magic numbers."""
    from dataclasses import replace

    features = extract(signals(), DEFAULT_PROFILE, NOW)
    baseline = OpportunityEngine(DEFAULT_PROFILE).score(features, BASELINES, NOW)

    recency_heavy = replace(
        DEFAULT_PROFILE,
        version="recency_heavy",
        opportunity_weights=replace(
            DEFAULT_PROFILE.opportunity_weights, recency=0.60
        ),
    )
    tuned = OpportunityEngine(recency_heavy).score(features, BASELINES, NOW)

    assert tuned.opportunity_score != baseline.opportunity_score
    assert tuned.profile_version == "recency_heavy"
