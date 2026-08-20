"""DOCX renderer, written directly against Office Open XML.

No dependency: a .docx is a ZIP holding a handful of XML parts, and `zipfile`
is in the standard library. The styles part below is what makes headings look
like headings in Word rather than plain runs.
"""

from __future__ import annotations

import io
import zipfile
from xml.sax.saxutils import escape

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

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

_OFFICE = "application/vnd.openxmlformats-officedocument.wordprocessingml"
_PACKAGE = "application/vnd.openxmlformats-package"

_CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    f'<Default Extension="rels" ContentType="{_PACKAGE}.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    f'<Override PartName="/word/document.xml" ContentType="{_OFFICE}.document.main+xml"/>'
    f'<Override PartName="/word/styles.xml" ContentType="{_OFFICE}.styles+xml"/>'
    f'<Override PartName="/docProps/core.xml" ContentType="{_PACKAGE}.core-properties+xml"/>'
    "</Types>"
)

_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

_ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    f'<Relationships xmlns="{_REL_NS}">'
    f'<Relationship Id="rId1" Type="{_REL_TYPE}/officeDocument"'
    ' Target="word/document.xml"/>'
    f'<Relationship Id="rId2" Type="{_REL_NS}/metadata/core-properties"'
    ' Target="docProps/core.xml"/>'
    "</Relationships>"
)

_DOCUMENT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    f'<Relationships xmlns="{_REL_NS}">'
    f'<Relationship Id="rId1" Type="{_REL_TYPE}/styles" Target="styles.xml"/>'
    "</Relationships>"
)

#: Half-point sizes, as OOXML measures them.
_STYLES = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="{W}">
  <w:docDefaults>
    <w:rPrDefault><w:rPr>
      <w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:sz w:val="21"/>
    </w:rPr></w:rPrDefault>
  </w:docDefaults>
  <w:style w:type="paragraph" w:styleId="Normal" w:default="1">
    <w:name w:val="Normal"/>
    <w:pPr><w:spacing w:after="120" w:line="276" w:lineRule="auto"/></w:pPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Title">
    <w:name w:val="Title"/><w:basedOn w:val="Normal"/>
    <w:pPr><w:spacing w:after="240"/></w:pPr>
    <w:rPr><w:b/><w:sz w:val="56"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>
    <w:pPr><w:spacing w:before="360" w:after="160"/>
      <w:pBdr><w:bottom w:val="single" w:sz="6" w:space="4" w:color="D0D0D0"/></w:pBdr>
    </w:pPr>
    <w:rPr><w:b/><w:sz w:val="34"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading2">
    <w:name w:val="heading 2"/><w:basedOn w:val="Normal"/>
    <w:pPr><w:spacing w:before="240" w:after="100"/></w:pPr>
    <w:rPr><w:b/><w:sz w:val="26"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Muted">
    <w:name w:val="Muted"/><w:basedOn w:val="Normal"/>
    <w:rPr><w:i/><w:color w:val="6B6B76"/><w:sz w:val="19"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Preformatted">
    <w:name w:val="Preformatted"/><w:basedOn w:val="Normal"/>
    <w:pPr><w:shd w:val="clear" w:fill="F4F4F5"/><w:spacing w:after="120"/>
      <w:ind w:left="240" w:right="240"/></w:pPr>
    <w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/><w:sz w:val="18"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="ListItem">
    <w:name w:val="List Item"/><w:basedOn w:val="Normal"/>
    <w:pPr><w:spacing w:after="60"/><w:ind w:left="360" w:hanging="180"/></w:pPr>
  </w:style>
</w:styles>"""


def _paragraph(text: str, style: str = "Normal", *, bold_prefix: str = "") -> str:
    """One paragraph, optionally opening with a bold label run."""
    runs = ""
    if bold_prefix:
        runs += (
            "<w:r><w:rPr><w:b/></w:rPr>"
            f'<w:t xml:space="preserve">{escape(bold_prefix)}</w:t></w:r>'
        )
    runs += f'<w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'
    return f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>{runs}</w:p>'


def _page_break() -> str:
    return '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'


def _core_properties(document: ExportDocument) -> str:
    stamp = document.generated_at.strftime("%Y-%m-%dT%H:%M:%SZ")
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties
  xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
  xmlns:dc="http://purl.org/dc/elements/1.1/"
  xmlns:dcterms="http://purl.org/dc/terms/"
  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <dc:title>{escape(document.plain_title())}</dc:title>
  <dc:creator>MediaFlow AI</dc:creator>
  <cp:lastModifiedBy>MediaFlow AI</cp:lastModifiedBy>
  <dcterms:created xsi:type="dcterms:W3CDTF">{stamp}</dcterms:created>
  <dcterms:modified xsi:type="dcterms:W3CDTF">{stamp}</dcterms:modified>
</cp:coreProperties>"""


def _build_body(document: ExportDocument) -> str:
    parts: list[str] = [
        _paragraph(document.plain_title(), "Title"),
        _paragraph("MediaFlow AI content package", "Muted"),
    ]
    for label, value in document.metadata:
        parts.append(_paragraph(value, "Normal", bold_prefix=f"{label}: "))

    for section in document.sections:
        parts.append(_page_break())
        parts.append(_paragraph(section.title, "Heading1"))

        if section.note:
            parts.append(_paragraph(section.note, "Muted"))
            continue

        for block in section.blocks:
            match block:
                case Heading(text=text):
                    parts.append(_paragraph(text, "Heading2"))
                case Paragraph(text=text, muted=muted):
                    parts.append(_paragraph(text, "Muted" if muted else "Normal"))
                case Bullets(items=items):
                    parts.extend(_paragraph(f"• {item}", "ListItem") for item in items)
                case Numbered(items=items):
                    parts.extend(
                        _paragraph(f"{index}. {item}", "ListItem")
                        for index, item in enumerate(items, start=1)
                    )
                case KeyValues(pairs=pairs):
                    parts.extend(
                        _paragraph(value, "ListItem", bold_prefix=f"{label}: ")
                        for label, value in pairs
                    )
                case Preformatted(text=text, label=block_label):
                    if block_label:
                        parts.append(_paragraph(block_label, "Heading2"))
                    parts.extend(
                        _paragraph(line or " ", "Preformatted")
                        for line in text.splitlines() or [""]
                    )
                case Divider():
                    parts.append(_paragraph("", "Normal"))

    parts.append(_paragraph("", "Normal"))
    parts.extend(_paragraph(line, "Muted") for line in document.footer)
    return "".join(parts)


def render(document: ExportDocument) -> bytes:
    body = _build_body(document)
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{W}"><w:body>{body}'
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134"/>'
        "</w:sectPr></w:body></w:document>"
    )

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _CONTENT_TYPES)
        archive.writestr("_rels/.rels", _ROOT_RELS)
        archive.writestr("docProps/core.xml", _core_properties(document))
        archive.writestr("word/_rels/document.xml.rels", _DOCUMENT_RELS)
        archive.writestr("word/styles.xml", _STYLES)
        archive.writestr("word/document.xml", document_xml)
    return buffer.getvalue()
