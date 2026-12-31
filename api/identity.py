"""The proposal's own name and acronym, as written on its first pages. Code only: not found stays empty."""
from __future__ import annotations

import io
import re
from pathlib import Path

PAGES = 5  # the Portal's general information and a Part B cover are at the start

_ACRONYM = re.compile(r"^[ \t]*(?:proposal[ \t]+)?acronym[ \t]*\*?[ \t]*(?::[ \t]*\n?[ \t]*|[ \t]+)"
                      r"([^\n#:*]{2,30}?)[ \t]*(?:#@.*)?$", re.I | re.M)
_TITLE = re.compile(r"^[ \t]*(?:proposal[ \t]+title|title[ \t]+of[ \t]+(?:the[ \t]+)?proposal|project[ \t]+title|"
                    r"full[ \t]+title)[ \t]*\*?[ \t]*(?::[ \t]*\n?[ \t]*|[ \t]+)"
                    r"(.+?)(?=\n[ \t]*(?:note that|duration|acronym|free keywords|abstract|list of|topic)\b|"
                    r"\n[ \t]*\n|#@|\Z)", re.I | re.M | re.S)


def find(text: str) -> dict:
    acronym = ""
    for match in _ACRONYM.finditer(text):
        value = " ".join(match.group(1).split())
        # a real acronym is short and has a capital or a digit; "of the proposal" is a label, not one
        if len(value.split()) <= 3 and re.search(r"[A-Z0-9]", value):
            acronym = value
            break
    name = ""
    match = _TITLE.search(text)
    if match:
        lines = [line.strip() for line in match.group(1).split("\n") if line.strip()]
        name = " ".join(" ".join(lines[:3]).split())[:250]
    return {"name": name, "acronym": acronym}


def read(path: str, extracted: dict | None) -> dict:
    """From the stored draft: the PDF's own lines, else the extracted blocks (Word)."""
    try:
        data = Path(path).read_bytes()
        if data[:4] == b"%PDF":
            from pypdf import PdfReader
            text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages[:PAGES])
        else:
            text = "\n".join(str(block.get("text", "")) for block in (extracted or {}).get("blocks", [])[:80])
        return find(text)
    except Exception:  # a report is still made without them
        return {"name": "", "acronym": ""}
