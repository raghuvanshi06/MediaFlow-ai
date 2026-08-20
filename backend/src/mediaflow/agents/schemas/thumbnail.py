"""ThumbnailAgent contract.

Produces the production specification for a thumbnail, not an image. The
``image_prompt`` is the seam for image generation later.
"""

from __future__ import annotations

from pydantic import Field

from mediaflow.agents.schemas.common import (
    HexColor,
    InputSchema,
    Line,
    StrictSchema,
    Text,
)


class ThumbnailInput(InputSchema):
    headline: Line
    summary: Text | None = None
    hook: Text | None = None
    emotion_hint: Line | None = None
    format: Line | None = None


class ThumbnailOutput(StrictSchema):
    emotion: Line = Field(description="The single feeling the frame must convey.")
    main_subject: Text
    background: Text
    #: Thumbnail text is read in under a second, so it stays very short.
    text: Line = Field(max_length=40)
    style: Text
    colors: list[HexColor] = Field(min_length=2, max_length=5)
    ctr_reason: Text = Field(description="Why this concept should earn the click.")
    image_prompt: Text = Field(
        description="A complete prompt for an image generator, used later."
    )
    composition: Text | None = None
    alternates: list[Line] = Field(
        default_factory=list, max_length=3, description="Other thumbnail text options."
    )
