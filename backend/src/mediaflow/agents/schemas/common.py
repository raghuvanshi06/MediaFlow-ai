"""Shared constraints for agent schemas.

Constraints are tight where correctness depends on them (scores, colours,
list sizes) and deliberately generous on natural-language fields — clipping
prose to an arbitrary length produces truncated output, not better output.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class StrictSchema(BaseModel):
    """Base for every agent output.

    ``extra="forbid"`` means an unexpected field is a validation failure that
    enters the repair loop rather than being silently dropped.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class InputSchema(BaseModel):
    """Base for agent inputs, which arrive from our own code and the API."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# --- strings ---------------------------------------------------------------

Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
"""A single short line: a title, a name, a label."""

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
"""A paragraph or several. Generous on purpose."""

Slug = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]

HexColor = Annotated[
    str, StringConstraints(pattern=r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
]

Url = Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=2000)]


# --- numbers ---------------------------------------------------------------

Score = Annotated[float, Field(ge=0, le=100)]
"""Every score and confidence in the system uses one 0-100 scale."""

Probability = Annotated[float, Field(ge=0, le=100)]

Ratio = Annotated[float, Field(ge=0, le=1)]

NonNegativeInt = Annotated[int, Field(ge=0)]
