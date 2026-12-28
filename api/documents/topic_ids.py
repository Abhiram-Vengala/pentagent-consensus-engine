"""Find Call and Topic IDs written in an uploaded proposal. Nothing is stored or logged, nothing leaves here.

Only finds what is written in the file. Whether an ID exists is decided afterwards by the resolver.
"""
from __future__ import annotations

import io
import re

from ..opportunities.identifiers import match_key, parse_input

PREFIXES = ("HORIZON", "ERC", "EURATOM")
NEAR_START = 4000      # characters of body text that count as "near the beginning"
MAX_PAGES = 300
MAX_CANDIDATES = 8
_DASHES = dict.fromkeys(map(ord, "‐‑‒–—−"), "-")
_FOUND = re.compile(r"(?<![A-Za-z0-9])(?:%s)(?:[-_][A-Za-z0-9]+)+" % "|".join(PREFIXES), re.I)


def _docx_texts(data: bytes) -> tuple[str, list[tuple[str, str]]]:
    """(body text, headers and footers). Every paragraph of the body counts, including those inside content
    controls and text boxes, which the normal reader does not return."""
    from docx import Document
    document = Document(io.BytesIO(data))
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

    def lines(element) -> str:
        return "\n".join("".join(t.text or "" for t in p.iter(f"{w}t")) for p in element.iter(f"{w}p"))

    parts = []
    for section in document.sections:
        for part in (section.first_page_header, section.header, section.first_page_footer, section.footer):
            if not part.is_linked_to_previous:
                parts.append(("page header or footer", lines(part._element)))
    return lines(document.element.body), parts


def _texts(data: bytes, kind: str) -> list[tuple[str, int | None, str, bool]]:
    """(where, page, text, near the beginning) for every part of the document."""
    if kind == "pdf":  # raw page text: the normal reader drops repeated page headers
        from pypdf import PdfReader
        pages = PdfReader(io.BytesIO(data)).pages
        return [(f"page {n}", n, pages[n - 1].extract_text() or "", n <= 2)
                for n in range(1, min(len(pages), MAX_PAGES) + 1)]
    body, parts = _docx_texts(data) if kind == "docx" else (data.decode("utf-8"), [])
    return [(where, None, text, True) for where, text in parts] + [
        ("start of the document", None, body[:NEAR_START], True),
        ("later in the document", None, body[NEAR_START:], False)]


def find(data: bytes, kind: str) -> list[dict]:
    """Candidates, likeliest first: near the beginning, then the more specific ID, then the more frequent."""
    found: dict[str, dict] = {}
    for where, page, text, near in _texts(data, kind):
        joined = re.sub(r"(?<=[A-Za-z0-9])-[ \t\r\n]+(?=[A-Z0-9])", "-", text.translate(_DASHES))  # ...CS- ECCC
        joined = re.sub(r"(?<=[A-Za-z0-9])[ \t]*\n[ \t]*-(?=[A-Z0-9])", "-", joined)               # ...CS <br> -ECCC
        for match in _FOUND.finditer(joined):
            written = re.sub(r"(_[A-Za-z0-9]*[a-z][A-Za-z0-9]*)+$", "", match.group(0))  # ..._PartB
            parsed = parse_input(written)
            # two or more parts after the programme: "Horizon-2020" is a programme name, not an ID
            if parsed is None or len(re.findall(r"[-_]", parsed.identifier)) < 2:
                continue
            key = match_key(parsed.identifier)
            entry = found.get(key)
            if entry is None:
                found[key] = {"identifier": parsed.identifier, "where": where, "page": page, "count": 1,
                              "near_start": near, "order": len(found)}
            else:
                entry["count"] += 1
    ranked = sorted(found.values(), key=lambda c: (
        not c["near_start"], -c["identifier"].count("-"), -c["count"], c["order"]))
    return [{k: v for k, v in c.items() if k != "order"} for c in ranked[:MAX_CANDIDATES]]
