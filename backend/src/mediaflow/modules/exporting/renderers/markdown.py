"""Markdown renderer."""

from __future__ import annotations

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


def render(document: ExportDocument) -> str:
    lines: list[str] = [f"# {document.plain_title()}", ""]

    for label, value in document.metadata:
        lines.append(f"**{label}:** {value}  ")
    lines.extend(["", "---", ""])

    for section in document.sections:
        lines.extend(_render_section(section))

    lines.extend(["---", ""])
    lines.extend(f"_{line}_  " for line in document.footer)
    return "\n".join(lines).rstrip() + "\n"


def _render_section(section: Section) -> list[str]:
    lines = [f"## {section.title}", ""]
    if section.note:
        lines.extend([f"> {section.note}", ""])
        return lines

    for block in section.blocks:
        match block:
            case Heading(text=text, level=level):
                lines.extend([f"{'#' * min(level + 1, 6)} {text}", ""])
            case Paragraph(text=text, muted=muted):
                lines.extend([f"_{text}_" if muted else text, ""])
            case Bullets(items=items):
                lines.extend([f"- {item}" for item in items])
                lines.append("")
            case Numbered(items=items):
                lines.extend(
                    [f"{index}. {item}" for index, item in enumerate(items, start=1)]
                )
                lines.append("")
            case KeyValues(pairs=pairs):
                lines.extend([f"- **{label}:** {value}" for label, value in pairs])
                lines.append("")
            case Preformatted(text=text, label=label):
                if label:
                    lines.append(f"**{label}**")
                lines.extend(["```", text, "```", ""])
            case Divider():
                lines.extend(["---", ""])

    return lines
