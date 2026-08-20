"""SEOAgent contract."""

from __future__ import annotations

from pydantic import Field, field_validator

from mediaflow.agents.schemas.common import (
    InputSchema,
    Line,
    Slug,
    StrictSchema,
    Text,
)


class SEOInput(InputSchema):
    headline: Line
    summary: Text | None = None
    hook: Text | None = None
    key_facts: list[Text] = Field(default_factory=list, max_length=15)
    format: Line | None = None


class Keyword(StrictSchema):
    term: Slug
    intent: Line = Field(description="What a viewer searching this actually wants.")


class SEOOutput(StrictSchema):
    #: YouTube truncates well before its 100-character limit.
    title: Line = Field(max_length=100)
    alternate_titles: list[Line] = Field(default_factory=list, max_length=4)
    description: Text
    tags: list[Slug] = Field(min_length=5, max_length=15)
    hashtags: list[Slug] = Field(min_length=1, max_length=8)
    keywords: list[Keyword] = Field(min_length=1, max_length=12)

    @field_validator("tags", "hashtags")
    @classmethod
    def _reject_duplicates(cls, value: list[str]) -> list[str]:
        """Repeated tags are the most common form of keyword stuffing."""
        seen = {item.lower().lstrip("#") for item in value}
        if len(seen) != len(value):
            raise ValueError("entries must be unique, ignoring case and any leading '#'")
        return value
