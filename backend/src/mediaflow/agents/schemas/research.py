"""ResearchAgent contract."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from mediaflow.agents.schemas.common import (
    InputSchema,
    Line,
    NonNegativeInt,
    StrictSchema,
    Text,
    Url,
)


class ResearchInput(InputSchema):
    headline: Line
    summary: Text | None = None
    source_name: Line | None = None
    source_url: Url | None = None
    published_at: datetime | None = None
    category: Line | None = None
    #: Optional editorial steer, e.g. "focus on the regulatory angle".
    angle: Text | None = None


class TimelineEntry(StrictSchema):
    when: Line = Field(description="Date, time or relative period.")
    what: Text


class KeyPerson(StrictSchema):
    name: Line
    role: Line
    relevance: Text


class KeyNumber(StrictSchema):
    label: Line
    value: Line
    context: Text = Field(description="Why this number matters.")


class Source(StrictSchema):
    """A source the model was actually given or could verify.

    The prompt forbids inventing these. ``supplied`` marks the sources that
    came from the news item itself rather than from the model.
    """

    title: Line
    url: Url | None = None
    supplied: bool = False


class ResearchOutput(StrictSchema):
    headline: Line
    summary: Text
    importance: Text = Field(description="Why this story matters right now.")
    timeline: list[TimelineEntry] = Field(default_factory=list, max_length=20)
    key_facts: list[Text] = Field(min_length=1, max_length=15)
    important_people: list[KeyPerson] = Field(default_factory=list, max_length=12)
    important_numbers: list[KeyNumber] = Field(default_factory=list, max_length=12)
    viewer_questions: list[Line] = Field(min_length=1, max_length=12)
    sources: list[Source] = Field(default_factory=list, max_length=15)
    #: Set when the model had no verifiable sources, so the UI can say so
    #: instead of implying the research is sourced.
    sources_unavailable: bool = False
    unresolved_questions: list[Line] = Field(default_factory=list, max_length=10)
    confidence: NonNegativeInt = Field(default=0, le=100)
