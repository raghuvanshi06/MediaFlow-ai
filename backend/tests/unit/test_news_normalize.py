"""Normalisation and fingerprinting: deterministic, and it invents nothing."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from mediaflow.modules.news.normalize import (
    canonicalize_url,
    clean_text,
    fingerprint_title,
    hash_url,
    normalize,
)
from mediaflow.modules.news.types import NormalizedStory, RawStory, RejectedStory

DEFAULTS = {"default_language": "en", "fallback_source_name": "fallback"}


def _raw(**overrides: object) -> RawStory:
    base: dict[str, object] = {
        "title": "Regulator opens inquiry",
        "url": "https://example.test/story",
        "source_name": "Example Wire",
        "published_at": datetime(2026, 8, 19, 9, 0, tzinfo=UTC),
    }
    return RawStory(**{**base, **overrides})


def _ok(story: RawStory) -> NormalizedStory:
    result = normalize(story, **DEFAULTS)
    assert isinstance(result, NormalizedStory), result
    return result


# --- text -------------------------------------------------------------------


def test_whitespace_is_collapsed_and_trimmed() -> None:
    assert clean_text("  a   b \n c  ", limit=100) == "a b c"
    assert clean_text("   ", limit=100) is None
    assert clean_text(None, limit=100) is None


def test_a_valid_story_normalises_fully() -> None:
    story = _ok(_raw(title="  Regulator   opens\ninquiry  "))
    assert story.title == "Regulator opens inquiry"
    assert story.source_name == "Example Wire"
    assert story.language == "en"
    assert story.url_hash == hash_url(story.canonical_url)


@pytest.mark.parametrize("title", ["", "   ", "[Removed]", "removed", None])
def test_empty_or_placeholder_titles_are_rejected(title: str | None) -> None:
    result = normalize(_raw(title=title), **DEFAULTS)
    assert isinstance(result, RejectedStory)
    assert result.reason == "missing_or_placeholder_title"


@pytest.mark.parametrize("url", [None, "", "not-a-url", "ftp://example.test/x"])
def test_missing_or_non_http_urls_are_rejected(url: str | None) -> None:
    result = normalize(_raw(url=url), **DEFAULTS)
    assert isinstance(result, RejectedStory)
    assert result.reason == "missing_or_invalid_url"


def test_missing_optional_fields_stay_none_rather_than_being_invented() -> None:
    story = _ok(_raw(summary=None, image_url=None, author=None, content=None))
    assert story.summary is None
    assert story.image_url is None
    assert story.author is None
    assert story.content is None


def test_an_invalid_image_url_is_dropped_not_kept() -> None:
    assert _ok(_raw(image_url="javascript:alert(1)")).image_url is None


def test_a_missing_source_name_falls_back_to_the_adapter() -> None:
    assert _ok(_raw(source_name=None)).source_name == "fallback"


# --- timestamps -------------------------------------------------------------


def test_naive_timestamps_are_treated_as_utc() -> None:
    story = _ok(_raw(published_at=datetime(2026, 8, 19, 9, 0)))
    assert story.published_at.tzinfo is not None
    assert story.published_at.utcoffset() is not None
    assert story.published_at.utcoffset().total_seconds() == 0


def test_a_missing_timestamp_is_substituted_and_the_substitution_is_recorded() -> None:
    """The column is NOT NULL, so a value is required; it is never passed off
    as the real publication time."""
    story = _ok(_raw(published_at=None))
    assert story.published_at is not None
    assert story.raw["_normalization"]["published_at_missing"] is True


def test_an_offset_timestamp_is_converted_to_utc() -> None:
    from datetime import timedelta, timezone

    ist = timezone(timedelta(hours=5, minutes=30))
    story = _ok(_raw(published_at=datetime(2026, 8, 19, 14, 30, tzinfo=ist)))
    assert story.published_at.hour == 9


# --- URLs -------------------------------------------------------------------


def test_tracking_parameters_are_stripped() -> None:
    plain = canonicalize_url("https://example.test/story")
    assert canonicalize_url("https://example.test/story?utm_source=x&fbclid=y") == plain
    assert canonicalize_url("https://example.test/story?gclid=z&ref=twitter") == plain


def test_meaningful_query_parameters_survive_and_are_ordered() -> None:
    assert canonicalize_url("https://example.test/s?b=2&a=1") == canonicalize_url(
        "https://example.test/s?a=1&b=2"
    )
    assert "id=42" in canonicalize_url("https://example.test/s?id=42")


def test_host_case_www_fragment_and_trailing_slash_are_normalised() -> None:
    variants = [
        "https://example.test/story",
        "https://EXAMPLE.test/story/",
        "https://www.example.test/story#section",
    ]
    assert len({canonicalize_url(url) for url in variants}) == 1


# --- fingerprints -----------------------------------------------------------


def test_case_punctuation_and_filler_words_do_not_change_the_fingerprint() -> None:
    base = fingerprint_title("Regulator opens inquiry")
    assert fingerprint_title("REGULATOR OPENS INQUIRY!") == base
    assert fingerprint_title("Regulator opens an inquiry.") == base
    assert fingerprint_title("  Regulator,  opens  inquiry  ") == base


def test_word_order_does_not_change_the_fingerprint() -> None:
    assert fingerprint_title("Inquiry opened by regulator") == fingerprint_title(
        "Regulator opened inquiry"
    )


def test_genuinely_different_headlines_fingerprint_differently() -> None:
    assert fingerprint_title("Regulator opens inquiry") != fingerprint_title(
        "Regulator closes inquiry"
    )
    assert fingerprint_title("Chip export licences reviewed") != fingerprint_title(
        "Steel tariffs raised"
    )


def test_fingerprinting_is_deterministic() -> None:
    assert fingerprint_title("Same headline") == fingerprint_title("Same headline")
