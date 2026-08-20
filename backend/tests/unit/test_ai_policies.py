"""Retry policy.

The single most expensive mistake this layer can make is retrying something
that will never succeed, so every non-retryable class is asserted explicitly.
"""

from __future__ import annotations

import pytest

from mediaflow.ai.policies import RetryPolicy, is_transient, retry_transport
from mediaflow.core.errors import (
    AIAuthError,
    AIInvalidOutputError,
    AIInvalidRequestError,
    AIProviderError,
    AIQuotaExceededError,
    AIRateLimitedError,
    AISafetyBlockedError,
    AITimeoutError,
)


async def _no_sleep(_seconds: float) -> None:
    """Collapse backoff so tests are instant but still exercise the waits."""
    return None


def test_only_genuinely_transient_failures_are_retried() -> None:
    assert is_transient(AIRateLimitedError("slow down"))
    assert is_transient(AITimeoutError("timed out"))
    assert is_transient(AIProviderError("503"))


@pytest.mark.parametrize(
    "error",
    [
        AIQuotaExceededError("quota gone"),
        AIAuthError("bad key"),
        AIInvalidRequestError("unknown model"),
        AISafetyBlockedError("blocked"),
        AIInvalidOutputError("malformed json"),
        ValueError("a plain bug"),
    ],
)
def test_non_transient_failures_are_never_retried(error: Exception) -> None:
    assert not is_transient(error)


async def test_transient_failure_is_retried_then_succeeds() -> None:
    attempts = 0

    async def flaky() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise AIRateLimitedError("429")
        return "ok"

    result = await retry_transport(flaky, RetryPolicy(max_attempts=3), sleep=_no_sleep)
    assert result == "ok"
    assert attempts == 3


async def test_quota_exhaustion_is_attempted_exactly_once() -> None:
    """Retrying an exhausted quota burns time and never succeeds."""
    attempts = 0

    async def exhausted() -> str:
        nonlocal attempts
        attempts += 1
        raise AIQuotaExceededError("quota gone")

    with pytest.raises(AIQuotaExceededError):
        await retry_transport(exhausted, RetryPolicy(max_attempts=5), sleep=_no_sleep)
    assert attempts == 1


@pytest.mark.parametrize(
    "error",
    [AIAuthError("bad key"), AIInvalidRequestError("bad model")],
)
async def test_configuration_failures_are_attempted_exactly_once(error: Exception) -> None:
    attempts = 0

    async def failing() -> str:
        nonlocal attempts
        attempts += 1
        raise error

    with pytest.raises(type(error)):
        await retry_transport(failing, RetryPolicy(max_attempts=5), sleep=_no_sleep)
    assert attempts == 1


async def test_malformed_output_is_not_retried_at_transport_level() -> None:
    """It is flagged retryable for the repair loop, not for the transport.

    Re-sending an identical prompt reproduces the same bad output.
    """
    attempts = 0

    async def malformed() -> str:
        nonlocal attempts
        attempts += 1
        raise AIInvalidOutputError("not json")

    with pytest.raises(AIInvalidOutputError):
        await retry_transport(malformed, RetryPolicy(max_attempts=5), sleep=_no_sleep)
    assert attempts == 1


async def test_retry_count_is_bounded_and_the_final_error_is_typed() -> None:
    attempts = 0

    async def always_rate_limited() -> str:
        nonlocal attempts
        attempts += 1
        raise AIRateLimitedError("429")

    with pytest.raises(AIRateLimitedError):
        await retry_transport(
            always_rate_limited, RetryPolicy(max_attempts=3), sleep=_no_sleep
        )
    assert attempts == 3


async def test_a_policy_of_one_attempt_disables_retrying() -> None:
    attempts = 0

    async def failing() -> str:
        nonlocal attempts
        attempts += 1
        raise AITimeoutError("timeout")

    with pytest.raises(AITimeoutError):
        await retry_transport(failing, RetryPolicy(max_attempts=1), sleep=_no_sleep)
    assert attempts == 1


def test_policy_derives_attempts_from_the_configured_retry_count() -> None:
    assert RetryPolicy.from_settings(3).max_attempts == 4
    assert RetryPolicy.from_settings(0).max_attempts == 1
