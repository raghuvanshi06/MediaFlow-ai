"""The error contract the frontend depends on."""

from __future__ import annotations

from mediaflow.core.errors import (
    AIQuotaExceededError,
    AIRateLimitedError,
    ErrorCode,
    NotFoundError,
)


def test_quota_exhaustion_is_never_retryable() -> None:
    # Retrying an exhausted quota burns time and never succeeds.
    error = AIQuotaExceededError("quota gone")
    assert error.code is ErrorCode.AI_QUOTA_EXCEEDED
    assert error.retryable is False
    assert error.status_code == 429


def test_short_term_rate_limiting_is_retryable() -> None:
    assert AIRateLimitedError("slow down").retryable is True


def test_payload_matches_the_documented_envelope() -> None:
    payload = NotFoundError("package missing").to_payload("corr-1")
    assert payload == {
        "error": {
            "code": "NOT_FOUND",
            "message": "package missing",
            "retryable": False,
            "correlation_id": "corr-1",
            "details": None,
        }
    }
