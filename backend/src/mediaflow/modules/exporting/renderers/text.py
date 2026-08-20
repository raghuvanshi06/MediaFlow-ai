"""Plain text renderer.

Fixed 78-column wrapping, so the output reads correctly in a terminal, an
email, or a teleprompter.
"""

from __future__ import annotations

import textwrap

from mediaflow.modules.exporting.document import (
    Bullets,
    Divider,
    ExportDocument,
    Heading,
    KeyValues,
    Numbered,
    Paragraph,
    Preformatted,
    Section,
)

WIDTH = 78


def _wrap(text: str, indent: str = "", first: str | None = None) -> list[str]:
    if not text.strip():
        return []
    return textwrap.wrap(
        text,
        width=WIDTH,
        initial_indent=first if first is not None else indent,
        subsequent_indent=indent,
    ) or [text]


def render(document: ExportDocument) -> str:
    lines: list[str] = [
        "=" * WIDTH,
        *_wrap(document.plain_title().upper()),
        "=" * WIDTH,
        "",
    ]

    width = max((len(label) for label, _ in document.metadata), default=0)
    for label, value in document.metadata:
        lines.append(f"{label.ljust(width)}  {value}")
    lines.append("")

    for section in document.sections:
        lines.extend(_render_section(section))

    lines.extend(["=" * WIDTH, *document.footer, ""])
    return "\n".join(lines)


def _render_section(section: Section) -> list[str]:
    lines = ["-" * WIDTH, section.title.upper(), "-" * WIDTH, ""]

    if section.note:
        lines.extend([*_wrap(section.note), ""])
        return lines

    for block in section.blocks:
        match block:
            case Heading(text=text):
                lines.extend([text, "~" * min(len(text), WIDTH), ""])
            case Paragraph(text=text):
                lines.extend([*_wrap(text), ""])
            case Bullets(items=items):
                for item in items:
                    lines.extend(_wrap(item, indent="    ", first="  - "))
                lines.append("")
            case Numbered(items=items):
                for index, item in enumerate(items, start=1):
                    lines.extend(_wrap(item, indent="     ", first=f"  {index}. "))
                lines.append("")
            case KeyValues(pairs=pairs):
                for label, value in pairs:
                    lines.extend(_wrap(f"{label}: {value}", indent="    "))
                lines.append("")
            case Preformatted(text=text, label=label):
                if label:
                    lines.append(label)
                lines.extend([f"    {line}" for line in text.splitlines()])
                lines.append("")
            case Divider():
                lines.extend(["-" * WIDTH, ""])

    return lines
