"""Export service.

One place decides which formats exist, what they are called, and how they are
served. Adding a format is a renderer plus a row in the table below.

Exports never regenerate anything: they read the package the pipeline already
produced.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from mediaflow.core.errors import ValidationError
from mediaflow.modules.exporting.builder import build_document
from mediaflow.modules.exporting.document import ExportDocument
from mediaflow.modules.exporting.renderers import docx as docx_renderer
from mediaflow.modules.exporting.renderers import json_renderer
from mediaflow.modules.exporting.renderers import markdown as markdown_renderer
from mediaflow.modules.exporting.renderers import pdf as pdf_renderer
from mediaflow.modules.exporting.renderers import text as text_renderer
from mediaflow.modules.packages.schemas import WorkspaceResponse

_SLUG_STRIP = re.compile(r"[^a-z0-9]+")
MAX_SLUG_CHARS = 60


class ExportFormat(StrEnum):
    MARKDOWN = "md"
    PDF = "pdf"
    DOCX = "docx"
    TXT = "txt"
    JSON = "json"


#: Spellings a caller might reasonably use.
_ALIASES = {
    "markdown": ExportFormat.MARKDOWN,
    "md": ExportFormat.MARKDOWN,
    "pdf": ExportFormat.PDF,
    "docx": ExportFormat.DOCX,
    "word": ExportFormat.DOCX,
    "txt": ExportFormat.TXT,
    "text": ExportFormat.TXT,
    "plain": ExportFormat.TXT,
    "json": ExportFormat.JSON,
}


@dataclass(frozen=True, slots=True)
class ExportSpec:
    extension: str
    media_type: str
    #: True when the renderer needs the raw workspace rather than the document.
    from_workspace: bool = False


SPECS: dict[ExportFormat, ExportSpec] = {
    ExportFormat.MARKDOWN: ExportSpec("md", "text/markdown; charset=utf-8"),
    ExportFormat.TXT: ExportSpec("txt", "text/plain; charset=utf-8"),
    ExportFormat.JSON: ExportSpec(
        "json", "application/json; charset=utf-8", from_workspace=True
    ),
    ExportFormat.PDF: ExportSpec("pdf", "application/pdf"),
    ExportFormat.DOCX: ExportSpec(
        "docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
}

_TEXT_RENDERERS: dict[ExportFormat, Callable[[ExportDocument], str]] = {
    ExportFormat.MARKDOWN: markdown_renderer.render,
    ExportFormat.TXT: text_renderer.render,
}

_BINARY_RENDERERS: dict[ExportFormat, Callable[[ExportDocument], bytes]] = {
    ExportFormat.PDF: pdf_renderer.render,
    ExportFormat.DOCX: docx_renderer.render,
}


@dataclass(frozen=True, slots=True)
class ExportResult:
    content: bytes
    media_type: str
    filename: str


def parse_format(value: str) -> ExportFormat:
    """Resolve a requested format, or fail with the documented envelope."""
    resolved = _ALIASES.get(value.strip().lower())
    if resolved is None:
        supported = ", ".join(sorted({fmt.value for fmt in ExportFormat}))
        raise ValidationError(
            f"Unsupported export format {value!r}. Supported formats: {supported}.",
            details={"supported": sorted({fmt.value for fmt in ExportFormat})},
        )
    return resolved


def slugify(text: str) -> str:
    """A filename a human can recognise in a downloads folder."""
    slug = _SLUG_STRIP.sub("-", text.lower()).strip("-")
    return slug[:MAX_SLUG_CHARS].strip("-") or "package"


class ExportService:
    """Renders a stored package into a downloadable file."""

    def export(self, workspace: WorkspaceResponse, export_format: ExportFormat) -> ExportResult:
        spec = SPECS[export_format]

        if spec.from_workspace:
            content = json_renderer.render(workspace).encode("utf-8")
        else:
            document = build_document(workspace)
            text_renderer_fn = _TEXT_RENDERERS.get(export_format)
            if text_renderer_fn is not None:
                content = text_renderer_fn(document).encode("utf-8")
            else:
                content = _BINARY_RENDERERS[export_format](document)

        stamp = workspace.created_at.strftime("%Y%m%d")
        filename = f"mediaflow-{stamp}-{slugify(workspace.headline)}.{spec.extension}"
        return ExportResult(
            content=content, media_type=spec.media_type, filename=filename
        )
