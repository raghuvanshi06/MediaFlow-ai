"""Transport retry policy, implemented once for every provider.

No agent contains a retry loop. Agents call the provider; the provider calls
``retry_transport``; the caller receives one clean, final, typed error.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from tenacity import (
    AsyncRetrying,
    RetryCallState,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

from mediaflow.core.errors import (
    AIProviderError,
    AIRateLimitedError,
    AITimeoutError,
    MediaFlowError,
)
from mediaflow.core.logging import get_logger

logger = get_logger(__name__)

#: Only genuinely transient transport failures are retried, and the set is
#: explicit rather than derived from ``error.retryable``.
#:
#: The distinction matters: AIInvalidOutputError is flagged retryable so the
#: Phase 5 repair loop can retry it *with corrective feedback*. Re-sending an
#: identical prompt here would only reproduce the same bad output while
#: spending quota, so it is deliberately excluded.
RETRYABLE_ERRORS: tuple[type[MediaFlowError], ...] = (
    AIRateLimitedError,
    AITimeoutError,
)


def is_transient(error: BaseException) -> bool:
    """Decide whether one more attempt could plausibly succeed.

    Quota exhaustion, authentication failures, invalid requests, safety
    blocks and malformed output all return False. Only rate limiting,
    timeouts and provider-side unavailability return True.
    """
    if isinstance(error, RETRYABLE_ERRORS):
        return True
    # The AIProviderError base itself represents provider-side 5xx.
    # Subclasses have already been decided above, so only the exact base
    # class qualifies here.
    return type(error) is AIProviderError


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Bounded exponential backoff with jitter.

    ``max_attempts`` counts total attempts, not retries, so 1 means no retry.
    """

    max_attempts: int = 3
    initial_backoff_s: float = 1.0
    max_backoff_s: float = 8.0
    jitter_s: float = 1.0

    @classmethod
    def from_settings(cls, max_retries: int) -> RetryPolicy:
        # AI_MAX_RETRIES is expressed as retries; attempts is one more.
        return cls(max_attempts=max(1, max_retries + 1))


def _log_retry(state: RetryCallState) -> None:
    error = state.outcome.exception() if state.outcome else None
    logger.warning(
        "ai.retry",
        attempt=state.attempt_number,
        error_type=type(error).__name__ if error else None,
        error_code=getattr(error, "code", None),
        sleep_s=round(state.idle_for, 2),
    )


async def retry_transport[T](
    operation: Callable[[], Awaitable[T]],
    policy: RetryPolicy,
    *,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    """Run ``operation``, retrying only transient transport failures.

    ``sleep`` is injectable so tests exercise backoff without waiting.
    The final failure is re-raised unchanged, so the caller always sees a
    typed error rather than a tenacity wrapper.
    """
    retrying = AsyncRetrying(
        retry=retry_if_exception(is_transient),
        stop=stop_after_attempt(policy.max_attempts),
        wait=wait_exponential_jitter(
            initial=policy.initial_backoff_s,
            max=policy.max_backoff_s,
            jitter=policy.jitter_s,
        ),
        before_sleep=_log_retry,
        reraise=True,
        sleep=sleep,
    )

    async for attempt in retrying:
        with attempt:
            return await operation()

    raise AssertionError("unreachable: tenacity always reraises or returns")  # pragma: no cover
