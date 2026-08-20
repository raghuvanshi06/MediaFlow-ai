"""Error taxonomy and the single structured envelope the API returns.

Two rules hold everywhere: a raw traceback never reaches the client, and an
error is never silently swallowed. Every failure is either retried
deliberately or surfaced as one of the codes below.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    """Stable machine-readable codes. The frontend switches on these."""

    VALIDATION_ERROR = "VALIDATION_ERROR"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"

    AI_QUOTA_EXCEEDED = "AI_QUOTA_EXCEEDED"
    AI_RATE_LIMITED = "AI_RATE_LIMITED"
    AI_TIMEOUT = "AI_TIMEOUT"
    AI_UNAVAILABLE = "AI_UNAVAILABLE"
    AI_AUTH_ERROR = "AI_AUTH_ERROR"
    AI_SAFETY_BLOCKED = "AI_SAFETY_BLOCKED"
    AI_INVALID_OUTPUT = "AI_INVALID_OUTPUT"
    AI_INVALID_REQUEST = "AI_INVALID_REQUEST"

    NEWS_FETCH_FAILED = "NEWS_FETCH_FAILED"
    NEWS_SOURCE_NOT_CONFIGURED = "NEWS_SOURCE_NOT_CONFIGURED"
    NEWS_SOURCE_UNAVAILABLE = "NEWS_SOURCE_UNAVAILABLE"
    NEWS_INVALID_RESPONSE = "NEWS_INVALID_RESPONSE"
    JOB_FAILED = "JOB_FAILED"
    CONFIGURATION_ERROR = "CONFIGURATION_ERROR"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class MediaFlowError(Exception):
    """Base for every deliberate failure in the application.

    Anything raised that is *not* one of these is a bug, and is reported as
    INTERNAL_ERROR with the detail withheld from the client.
    """

    code: ErrorCode = ErrorCode.INTERNAL_ERROR
    status_code: int = 500
    retryable: bool = False

    def __init__(
        self,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        retryable: bool | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details
        if retryable is not None:
            self.retryable = retryable

    def to_payload(self, correlation_id: str | None = None) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code.value,
                "message": self.message,
                "retryable": self.retryable,
                "correlation_id": correlation_id,
                "details": self.details,
            }
        }


# --- Request-shaped failures ------------------------------------------------


class ValidationError(MediaFlowError):
    code = ErrorCode.VALIDATION_ERROR
    status_code = 400


class NotFoundError(MediaFlowError):
    code = ErrorCode.NOT_FOUND
    status_code = 404


class ConflictError(MediaFlowError):
    code = ErrorCode.CONFLICT
    status_code = 409


class NotImplementedYetError(MediaFlowError):
    """A documented endpoint whose implementing phase has not landed.

    Explicit and typed, so an unbuilt route can never be mistaken for a bug.
    """

    code = ErrorCode.NOT_IMPLEMENTED
    status_code = 501


class ConfigurationError(MediaFlowError):
    """Raised at startup, never mid-request."""

    code = ErrorCode.CONFIGURATION_ERROR
    status_code = 500


# --- AI provider failures ---------------------------------------------------


class AIProviderError(MediaFlowError):
    code = ErrorCode.AI_UNAVAILABLE
    status_code = 503
    retryable = True


class AIQuotaExceededError(AIProviderError):
    """Quota is exhausted, as distinct from a short-term rate limit.

    Deliberately NOT retryable. Retrying an exhausted quota burns time and
    never succeeds.
    """

    code = ErrorCode.AI_QUOTA_EXCEEDED
    status_code = 429
    retryable = False


class AIRateLimitedError(AIProviderError):
    code = ErrorCode.AI_RATE_LIMITED
    status_code = 429
    retryable = True


class AITimeoutError(AIProviderError):
    code = ErrorCode.AI_TIMEOUT
    status_code = 504
    retryable = True


class AIAuthError(AIProviderError):
    code = ErrorCode.AI_AUTH_ERROR
    status_code = 502
    retryable = False


class AISafetyBlockedError(AIProviderError):
    code = ErrorCode.AI_SAFETY_BLOCKED
    status_code = 422
    retryable = False


class AIInvalidRequestError(AIProviderError):
    """The request itself is wrong: bad arguments, or an unknown model.

    Not retryable. A malformed request stays malformed, and an unsupported
    model does not become supported by asking again.
    """

    code = ErrorCode.AI_INVALID_REQUEST
    status_code = 400
    retryable = False


class AIInvalidOutputError(AIProviderError):
    """Model output failed schema or semantic validation.

    Marked retryable because the *repair loop* may retry it with corrective
    feedback. The transport retry must not: re-sending the identical prompt
    is what produced the bad output in the first place. See
    ``ai/policies.py`` for how that distinction is enforced.
    """

    code = ErrorCode.AI_INVALID_OUTPUT
    status_code = 422
    retryable = True


# --- Domain failures --------------------------------------------------------


class NewsFetchError(MediaFlowError):
    code = ErrorCode.NEWS_FETCH_FAILED
    status_code = 502
    retryable = True


class NewsSourceNotConfiguredError(MediaFlowError):
    """The configured news provider is missing its credential.

    A configuration problem, not a transport one: retrying changes nothing
    until the key is set.
    """

    code = ErrorCode.NEWS_SOURCE_NOT_CONFIGURED
    status_code = 503
    retryable = False


class NewsSourceUnavailableError(NewsFetchError):
    """The provider is reachable but not answering usefully right now."""

    code = ErrorCode.NEWS_SOURCE_UNAVAILABLE
    status_code = 503
    retryable = True


class NewsInvalidResponseError(NewsFetchError):
    """The provider answered with something we cannot parse.

    Not retryable: the same request will be parsed the same way.
    """

    code = ErrorCode.NEWS_INVALID_RESPONSE
    status_code = 502
    retryable = False


class JobFailedError(MediaFlowError):
    code = ErrorCode.JOB_FAILED
    status_code = 500
