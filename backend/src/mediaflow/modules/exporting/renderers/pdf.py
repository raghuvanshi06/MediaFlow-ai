"""PDF renderer, written directly against the PDF 1.4 specification.

No dependency: a text PDF is a small object graph plus a content stream, and
the base-14 fonts are guaranteed present in every reader. The AFM width tables
below are what allow real proportional wrapping rather than monospace
approximation.

Deliberate limits: text only, no embedded fonts, and characters outside
WinAnsi are transliterated. That is the honest trade for zero dependencies —
if rich layout is ever needed, this is the file to replace.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from mediaflow.modules.exporting.document import (
    Bullets,
    Divider,
    ExportDocument,
    Heading,
    KeyValues,
    Numbered,
    Paragraph,
    Preformatted,
)

# --- page geometry (PostScript points) --------------------------------------

PAGE_WIDTH = 595.28  # A4
PAGE_HEIGHT = 841.89
MARGIN_X = 56.0
MARGIN_TOP = 64.0
MARGIN_BOTTOM = 56.0
CONTENT_WIDTH = PAGE_WIDTH - 2 * MARGIN_X

FONT_REGULAR = "F1"
FONT_BOLD = "F2"
FONT_MONO = "F3"

#: Helvetica advance widths, /1000 em, for ASCII 32..126, from the AFM.
_HELVETICA = (
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
)

#: Helvetica-Bold advance widths, same range.
_HELVETICA_BOLD = (
    278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611,
    975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556,
    333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611,
    611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584,
)

_MONO_WIDTH = 600  # Courier is monospace.

#: Typographic characters the model produces, mapped into WinAnsi.
_TRANSLITERATE = str.maketrans(
    {
        "\u2018": "'", "\u2019": "'",  # single quotes
        "\u201c": '"', "\u201d": '"',  # double quotes
        "\u2013": "-", "\u2014": "--",  # en and em dash
        "\u2026": "...", "\u00a0": " ",  # ellipsis, non-breaking space
        "\u2022": "-", "\u2192": "->",  # bullet, arrow
        "\u2265": ">=", "\u2264": "<=",
    }
)


def _sanitise(text: str) -> str:
    """Reduce text to something WinAnsiEncoding can represent."""
    translated = text.translate(_TRANSLITERATE)
    return translated.encode("cp1252", errors="replace").decode("cp1252")


def _escape(text: str) -> str:
    """Escape the three characters that are special inside a PDF string."""
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def _text_width(text: str, size: float, font: str) -> float:
    if font == FONT_MONO:
        return len(text) * _MONO_WIDTH * size / 1000
    widths = _HELVETICA_BOLD if font == FONT_BOLD else _HELVETICA
    total = 0
    for character in text:
        index = ord(character) - 32
        total += widths[index] if 0 <= index < len(widths) else 556
    return total * size / 1000


def _wrap(text: str, size: float, font: str, width: float) -> list[str]:
    """Greedy wrap using real glyph widths."""
    lines: list[str] = []
    for source_line in text.split("\n"):
        words = source_line.split()
        if not words:
            lines.append("")
            continue
        current = words[0]
        for word in words[1:]:
            candidate = f"{current} {word}"
            if _text_width(candidate, size, font) <= width:
                current = candidate
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


@dataclass
class _Cursor:
    """Tracks the write position and emits page breaks as it fills."""

    pages: list[list[str]] = field(default_factory=lambda: [[]])
    y: float = PAGE_HEIGHT - MARGIN_TOP

    @property
    def page(self) -> list[str]:
        return self.pages[-1]

    def ensure(self, needed: float) -> None:
        if self.y - needed < MARGIN_BOTTOM:
            self.pages.append([])
            self.y = PAGE_HEIGHT - MARGIN_TOP

    def text(
        self,
        content: str,
        *,
        size: float = 10.0,
        font: str = FONT_REGULAR,
        leading: float = 14.0,
        indent: float = 0.0,
        grey: float | None = None,
    ) -> None:
        for line in _wrap(_sanitise(content), size, font, CONTENT_WIDTH - indent):
            self.ensure(leading)
            self.y -= leading
            if not line:
                continue
            colour = f"{grey:.2f} {grey:.2f} {grey:.2f} rg\n" if grey is not None else ""
            reset = "0 0 0 rg\n" if grey is not None else ""
            self.page.append(
                f"{colour}BT /{font} {size} Tf "
                f"{MARGIN_X + indent:.2f} {self.y:.2f} Td "
                f"({_escape(line)}) Tj ET\n{reset}"
            )

    def gap(self, amount: float) -> None:
        self.ensure(amount)
        self.y -= amount

    def rule(self, grey: float = 0.85) -> None:
        self.ensure(12)
        self.y -= 8
        self.page.append(
            f"{grey:.2f} {grey:.2f} {grey:.2f} RG 0.7 w "
            f"{MARGIN_X:.2f} {self.y:.2f} m {PAGE_WIDTH - MARGIN_X:.2f} {self.y:.2f} l S\n"
        )
        self.y -= 6

    def page_break(self) -> None:
        if self.page:
            self.pages.append([])
        self.y = PAGE_HEIGHT - MARGIN_TOP


def render(document: ExportDocument) -> bytes:
    cursor = _Cursor()

    # --- title page ---
    cursor.gap(120)
    cursor.text(document.plain_title(), size=22, font=FONT_BOLD, leading=27)
    cursor.gap(10)
    cursor.text("MediaFlow AI content package", size=11, grey=0.45)
    cursor.rule()
    cursor.gap(6)
    for label, value in document.metadata:
        cursor.text(f"{label}: {value}", size=10, leading=15)

    # --- sections ---
    for section in document.sections:
        cursor.page_break()
        cursor.text(section.title, size=16, font=FONT_BOLD, leading=21)
        cursor.rule()
        cursor.gap(4)

        if section.note:
            cursor.text(section.note, size=10, grey=0.4, leading=14)
            continue

        for block in section.blocks:
            match block:
                case Heading(text=text):
                    cursor.gap(6)
                    cursor.text(text, size=12, font=FONT_BOLD, leading=16)
                case Paragraph(text=text, muted=muted):
                    cursor.text(
                        text,
                        size=9 if muted else 10,
                        grey=0.45 if muted else None,
                        leading=13 if muted else 14,
                    )
                    cursor.gap(4)
                case Bullets(items=items):
                    for item in items:
                        cursor.text(f"- {item}", indent=10, leading=14)
                    cursor.gap(4)
                case Numbered(items=items):
                    for index, item in enumerate(items, start=1):
                        cursor.text(f"{index}. {item}", indent=10, leading=14)
                    cursor.gap(4)
                case KeyValues(pairs=pairs):
                    for label, value in pairs:
                        cursor.text(f"{label}: {value}", indent=10, leading=14)
                    cursor.gap(4)
                case Preformatted(text=text, label=block_label):
                    if block_label:
                        cursor.text(block_label, size=10, font=FONT_BOLD, leading=14)
                    cursor.text(text, size=9, font=FONT_MONO, indent=10, leading=12)
                    cursor.gap(4)
                case Divider():
                    cursor.rule()

    # --- footer on the final page ---
    cursor.gap(14)
    cursor.rule()
    for line in document.footer:
        cursor.text(line, size=8, grey=0.5, leading=11)

    return _assemble(cursor.pages)


def _assemble(pages: list[list[str]]) -> bytes:
    """Write the object graph and a correct cross-reference table."""
    if not pages or not any(pages):
        pages = [[]]

    fonts = {
        FONT_REGULAR: "Helvetica",
        FONT_BOLD: "Helvetica-Bold",
        FONT_MONO: "Courier",
    }
    font_count = len(fonts)
    # 1 catalog, 2 pages tree, then fonts, then (page, content) per page.
    first_font_id = 3
    first_page_id = first_font_id + font_count

    objects: dict[int, bytes] = {}
    page_ids = [first_page_id + index * 2 for index in range(len(pages))]

    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    objects[2] = (
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode("latin-1")
    )

    for offset, base_font in enumerate(fonts.values()):
        objects[first_font_id + offset] = (
            f"<< /Type /Font /Subtype /Type1 /BaseFont /{base_font} "
            f"/Encoding /WinAnsiEncoding >>"
        ).encode("latin-1")
    font_resources = " ".join(
        f"/{alias} {first_font_id + offset} 0 R"
        for offset, alias in enumerate(fonts)
    )

    for index, page_content in enumerate(pages):
        page_id = page_ids[index]
        content_id = page_id + 1
        stream = "".join(page_content).encode("latin-1", errors="replace")
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R "
            f"/MediaBox [0 0 {PAGE_WIDTH:.2f} {PAGE_HEIGHT:.2f}] "
            f"/Resources << /Font << {font_resources} >> >> "
            f"/Contents {content_id} 0 R >>"
        ).encode("latin-1")
        objects[content_id] = (
            f"<< /Length {len(stream)} >>\nstream\n".encode("latin-1")
            + stream
            + b"\nendstream"
        )

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: dict[int, int] = {}
    for object_id in sorted(objects):
        offsets[object_id] = len(out)
        out += f"{object_id} 0 obj\n".encode("latin-1")
        out += objects[object_id]
        out += b"\nendobj\n"

    xref_position = len(out)
    highest = max(objects)
    out += f"xref\n0 {highest + 1}\n".encode("latin-1")
    out += b"0000000000 65535 f \n"
    for object_id in range(1, highest + 1):
        out += f"{offsets[object_id]:010d} 00000 n \n".encode("latin-1")

    out += (
        f"trailer\n<< /Size {highest + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_position}\n%%EOF\n"
    ).encode("latin-1")
    return bytes(out)
