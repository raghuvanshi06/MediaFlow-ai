"""The provider abstraction agents depend on.

Agents import this Protocol, never a concrete provider and never the Google
SDK. Adding a second provider later means one new file under ``providers/``
and no change to any agent.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from pydantic import BaseModel

from mediaflow.ai.types import AICapability, AIRequest, AIResponse, StructuredResult


@runtime_checkable
class AIProvider(Protocol):
    """Contract every provider implements."""

    @property
    def name(self) -> str:
        """Stable identifier recorded on every AI run, e.g. ``gemini``."""
        ...

    def model_for(self, request: AIRequest) -> str:
        """Resolve the concrete model for this request through Settings."""
        ...

    def supports(self, capability: AICapability) -> bool: ...

    async def generate(self, request: AIRequest) -> AIResponse:
        """Free-form text generation."""
        ...

    async def generate_structured[T: BaseModel](
        self, request: AIRequest, schema: type[T]
    ) -> StructuredResult[T]:
        """Schema-constrained generation.

        The schema is handed to the provider so malformed output is largely
        prevented rather than repaired afterwards. Implementations validate
        the result before returning, so callers never parse raw text
        themselves.
        """
        ...

    async def close(self) -> None:
        """Release any transport resources."""
        ...
