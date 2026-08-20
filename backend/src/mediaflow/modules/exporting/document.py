"""The neutral export document.

A package is converted once into this shape, and every renderer walks it. That
is what keeps the five formats saying exactly the same thing: adding a format
means adding a renderer, never re-deciding what an export contains.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True, slots=True)
class Heading:
    text: str
    level: int = 2


@dataclass(frozen=True, slots=True)
class Paragraph:
    text: str
    #: Rendered smaller and muted where the format supports it.
    muted: bool = False


@dataclass(frozen=True, slots=True)
class Bullets:
    items: list[str]


@dataclass(frozen=True, slots=True)
class Numbered:
    items: list[str]


@dataclass(frozen=True, slots=True)
class KeyValues:
    """Label/value pairs, the workhorse of the analysis and SEO sections."""

    pairs: list[tuple[str, str]]


@dataclass(frozen=True, slots=True)
class Preformatted:
    """Verbatim text, such as the image-generation prompt."""

    text: str
    label: str | None = None


@dataclass(frozen=True, slots=True)
class Divider:
    pass


Block = Heading | Paragraph | Bullets | Numbered | KeyValues | Preformatted | Divider


@dataclass(frozen=True, slots=True)
class Section:
    title: str
    blocks: list[Block]
    #: Set when the section could not be generated, so the export says so
    #: rather than silently omitting it.
    note: str | None = None


@dataclass(frozen=True, slots=True)
class ExportDocument:
    """One package, ready to render."""

    title: str
    package_id: str
    generated_at: datetime
    #: The title-page facts.
    metadata: list[tuple[str, str]]
    sections: list[Section]
    footer: list[str] = field(default_factory=list)

    def plain_title(self) -> str:
        return self.title.strip() or "Untitled package"
