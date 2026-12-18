"""Turn a DOCX, PDF or text file into ordered blocks: headings, paragraphs and tables."""
from __future__ import annotations

import io
import re

from ..pdftext import normalise
from .layout import pdf_blocks, table_label

TAGS = re.compile(r"#[@§$%&].*?[@§$%&]#")  # markers the official forms carry
NUMBERED = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,2})\.?\s+(\S.*)$")
BULLET = re.compile(r"^(?:[•▪●◦➢]|[–o-]\s)\s*")
CAPTION = re.compile(r"^Table\s+(\d+(?:\.\d+)*(?:\s?\.?\s?[a-z])?)\b", re.I)


def _heading_parts(text: str) -> tuple[str | None, str]:
    found = NUMBERED.match(text)
    return (found.group(1), found.group(2).strip()) if found else (None, text.strip())


def _looks_like_heading(line: str) -> bool:
    found = NUMBERED.match(line)
    if not found or len(line) > 120 or re.search(r"\.{4,}|[.;:,]$", line):
        return False
    title = found.group(2)
    return title[:1].isupper() and len(title.split()) <= 16 and int(found.group(1).split(".")[0]) <= 12


def _docx(data: bytes):
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    try:
        document = Document(io.BytesIO(data))
        for child in document.element.body.iterchildren():
            if child.tag.endswith("}p"):
                yield Paragraph(child, document)
            elif child.tag.endswith("}tbl"):
                yield Table(child, document)
    except Exception as exc:
        raise ValueError(f"the DOCX could not be read ({type(exc).__name__})") from exc


def _table_text(table) -> str:
    rows = []
    for row in table.rows:
        cells = []
        for cell in row.cells:
            value = normalise(cell.text)
            if not cells or value != cells[-1]:  # merged cells repeat
                cells.append(value)
        rows.append(" | ".join(cells))
    return "\n".join(r for r in rows if r.strip(" |"))


def docx_text(data: bytes) -> str:
    return "\n".join(_table_text(i) if hasattr(i, "rows") else i.text for i in _docx(data))


def _docx_blocks(data: bytes) -> list[dict]:
    blocks, counters = [], [0, 0, 0]
    for item in _docx(data):
        if hasattr(item, "rows"):
            blocks.append({"type": "table", "text": _table_text(item), "style": "Table"})
            continue
        text = " ".join(TAGS.sub("", item.text).split())
        if not text:
            continue
        style = (item.style.name if item.style is not None else "") or ""
        styled = re.match(r"(?i)^heading\s*(\d)", style)
        number, title = _heading_parts(text)
        if styled and len(text) <= 200:
            level = int(styled.group(1))
            synthesised = False
            if level <= 3:  # Word's automatic numbering is not part of the paragraph text
                if number:
                    parts = [int(p) for p in number.split(".")]
                    counters = (parts + [0, 0, 0])[:3]
                else:
                    counters[level - 1] += 1
                    counters[level:] = [0] * (3 - level)
                    synthesised = True
            blocks.append({"type": "heading", "level": number.count(".") + 1 if number else level,
                           "number": number or (".".join(str(c) for c in counters[:level]) if level <= 3 else None),
                           "synthesised": synthesised, "text": title, "style": style, "strength": "strong",
                           "reason": "Word heading style"})
        elif _looks_like_heading(text) and number and ("." in number or any(r.bold for r in item.runs)):
            blocks.append({"type": "heading", "level": number.count(".") + 1, "number": number,
                           "text": title, "style": style, "strength": "medium", "reason": "numbered line"})
        elif (style.lower() == "caption" or re.match(r"(?i)^(table|figure|gantt chart)\s*\d[\d.]*\s?[a-z]?\s*[:.–-]", text)) \
                and len(text) <= 220:
            blocks.append({"type": "caption", "text": text, "style": style,
                           "label": None if text.lower().startswith("fig") else table_label(text)})
        else:
            blocks.append({"type": "list" if "list" in style.lower() else "paragraph", "text": text,
                           "style": style})
    return blocks


def _line_blocks(lines: list[tuple[int | None, str]], markdown: bool = False) -> list[dict]:
    blocks: list[dict] = []
    buffer: list[str] = []
    start_page: int | None = None

    def flush():
        if buffer:
            blocks.append({"type": "paragraph", "text": " ".join(buffer), "page": start_page})
            buffer.clear()

    for page, raw in lines:
        line = " ".join(TAGS.sub("", raw).split())
        if not line:
            flush()
            continue
        hashes = re.match(r"^(#{1,6})\s+(.*)$", line) if markdown else None
        if hashes:
            flush()
            number, title = _heading_parts(hashes.group(2))
            blocks.append({"type": "heading", "level": number.count(".") + 1 if number else len(hashes.group(1)),
                           "number": number, "text": title, "page": page})
        elif _looks_like_heading(line):
            flush()
            number, title = _heading_parts(line)
            blocks.append({"type": "heading", "level": number.count(".") + 1, "number": number,
                           "text": title, "page": page})
        elif BULLET.match(line) or CAPTION.match(line):
            flush()
            blocks.append({"type": "list" if BULLET.match(line) else "paragraph", "text": line, "page": page})
        else:
            if not buffer:
                start_page = page
            buffer.append(line)
            if line.endswith((".", ":", "?", "!")):
                flush()
    flush()
    return blocks


def extract(data: bytes, kind: str) -> dict:
    """{blocks, stats, warnings}. Raises ValueError with a message that is safe to show."""
    warnings: list[str] = []
    pages = None
    layout_stats: dict = {}
    removed: list[dict] = []
    if kind == "pdf":
        blocks, layout_stats, removed = pdf_blocks(data)
        from pypdf import PdfReader
        pages = len(PdfReader(io.BytesIO(data)).pages)
        if not blocks:
            raise ValueError("no readable text (is this a scan or an image-only file?)")
        warnings.append("Headings in a PDF are recognised from fonts and numbering; a .docx file is read "
                        "more accurately.")
    elif kind == "docx":
        blocks = _docx_blocks(data)
    else:
        blocks = _line_blocks([(None, ln) for ln in data.decode("utf-8").splitlines()], markdown=True)
    for index, block in enumerate(blocks):
        block.update(index=index, level=block.get("level", 0), number=block.get("number"),
                     page=block.get("page"), style=block.get("style", ""))
    text = " ".join(b["text"] for b in blocks)
    if not text.strip():
        raise ValueError("no readable text")
    printable = sum(c.isprintable() or c.isspace() for c in text) / len(text)
    stats = {"pages": pages, "words": len(text.split()), "characters": len(text),
             "headings": sum(b["type"] == "heading" for b in blocks),
             "tables": sum(b["type"] == "table" for b in blocks),
             "printable_ratio": round(printable, 3), "body_font_size": None, "footnotes": 0, "headers_footers": 0,
             "run_in_headings": 0, "captions": sum(b["type"] == "caption" for b in blocks), **layout_stats}
    return {"blocks": blocks, "stats": stats, "warnings": warnings, "removed": removed[:200]}


def as_heading(block: dict) -> dict:
    """A weak candidate (a numbered line in body text) read as a heading, when a template calls for it."""
    if block.get("strength") != "weak" or block["type"] == "heading":
        return block
    number = block["heading_number"]
    return {**block, "type": "heading", "number": number, "text": block["heading_title"],
            "level": number.count(".") + 1}
