"""Normalisation and fingerprinting.

Entirely deterministic: same input, same output, no AI, no network, no clock
dependence beyond the explicit fallback below. Nothing here invents a fact —
a story missing something essential is rejected with a reason rather than
filled in.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import UTC, datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from mediaflow.core.clock import utcnow
from mediaflow.modules.news.types import NormalizedStory, RawStory, RejectedStory

#: Providers use these to mark content they cannot serve.
_PLACEHOLDER_TITLES = frozenset({"[removed]", "removed", "null", "none", "untitled"})

#: Tracking parameters. Two links to the same article differ only by these,
#: so stripping them is what makes URL-based deduplication work at all.
_TRACKING_PARAM_PREFIXES = ("utm_", "pk_", "mc_", "_hs")
_TRACKING_PARAMS = frozenset(
    {
        "fbclid",
        "gclid",
        "dclid",
        "msclkid",
        "igshid",
        "ref",
        "referrer",
        "source",
        "cmpid",
        "ito",
        "smid",
        "sref",
    }
)

#: Removed before fingerprinting so "Regulator opens an inquiry" and
#: "Regulator opens inquiry" collapse to the same story.
_FINGERPRINT_STOPWORDS = frozenset(
    {"a", "an", "the", "of", "to", "in", "on", "for", "and", "as", "at", "by", "is", "its"}
)

_WHITESPACE = re.compile(r"\s+")
_PUNCTUATION = re.compile(r"[^\w\s]", re.UNICODE)
_MAX_TITLE_CHARS = 500
_MAX_SUMMARY_CHARS = 4000
_MAX_CONTENT_CHARS = 20_000


def clean_text(value: str | None, *, limit: int) -> str | None:
    """Collapse whitespace, normalise unicode, cap length."""
    if value is None:
        return None
    text = _WHITESPACE.sub(" ", unicodedata.normalize("NFKC", value)).strip()
    if not text:
        return None
    return text[:limit]


def canonicalize_url(url: str) -> str:
    """Strip what does not identify the article.

    Lowercases the host, drops the fragment and tracking parameters, and
    removes a trailing slash. Query parameters that survive are sorted so two
    equivalent URLs produce one identical string.
    """
    parts = urlsplit(url.strip())
    scheme = (parts.scheme or "https").lower()
    netloc = parts.netloc.lower().removeprefix("www.")

    kept = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=False)
        if key.lower() not in _TRACKING_PARAMS
        and not key.lower().startswith(_TRACKING_PARAM_PREFIXES)
    ]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((scheme, netloc, path, urlencode(sorted(kept)), ""))


def hash_url(canonical_url: str) -> str:
    return hashlib.sha256(canonical_url.encode()).hexdigest()


def fingerprint_title(title: str) -> str:
    """Identity hash for a headline.

    Case, punctuation, filler words and word order are all discarded, so the
    same story reported with small wording differences fingerprints alike.
    Two genuinely different headlines almost never share a token multiset.
    """
    text = unicodedata.normalize("NFKC", title).lower()
    text = _PUNCTUATION.sub(" ", text)
    tokens = [token for token in text.split() if token and token not in _FINGERPRINT_STOPWORDS]
    if not tokens:
        tokens = text.split()
    return hashlib.sha256(" ".join(sorted(tokens)).encode()).hexdigest()


def _valid_http_url(url: str | None) -> str | None:
    if not url:
        return None
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    return url.strip()


def normalize(
    story: RawStory, *, default_language: str, fallback_source_name: str
) -> NormalizedStory | RejectedStory:
    """Turn a raw story into something persistable, or say why not."""
    title = clean_text(story.title, limit=_MAX_TITLE_CHARS)
    if not title or title.lower() in _PLACEHOLDER_TITLES:
        return RejectedStory(reason="missing_or_placeholder_title", url=story.url)

    url = _valid_http_url(story.url)
    if url is None:
        return RejectedStory(reason="missing_or_invalid_url", title=title)

    canonical = canonicalize_url(url)

    published_at = story.published_at
    raw = dict(story.raw)
    if published_at is None:
        # The column is NOT NULL and a publication time cannot be invented,
        # so the ingestion time is used and the substitution is recorded.
        published_at = utcnow()
        raw["_normalization"] = {"published_at_missing": True}
    elif published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=UTC)
    else:
        published_at = published_at.astimezone(UTC)

    source_name = clean_text(story.source_name, limit=200) or fallback_source_name
    language = (clean_text(story.language, limit=8) or default_language).lower()[:8]

    return NormalizedStory(
        external_id=clean_text(story.external_id, limit=200),
        title=title,
        summary=clean_text(story.summary, limit=_MAX_SUMMARY_CHARS),
        content=clean_text(story.content, limit=_MAX_CONTENT_CHARS),
        author=clean_text(story.author, limit=200),
        source_name=source_name,
        url=url,
        canonical_url=canonical,
        url_hash=hash_url(canonical),
        title_fingerprint=fingerprint_title(title),
        image_url=_valid_http_url(story.image_url),
        published_at=published_at,
        language=language,
        category=clean_text(story.category, limit=64),
        raw=raw,
    )


def is_future_dated(published_at: datetime, *, tolerance_minutes: int = 120) -> bool:
    """Feeds occasionally publish ahead of the clock; useful for sanity checks."""
    return (published_at - utcnow()).total_seconds() > tolerance_minutes * 60
