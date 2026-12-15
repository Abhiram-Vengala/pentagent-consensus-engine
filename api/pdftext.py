"""Text from PDF files: plain text per page, plus positioned spans for reading tables and bold text."""
from __future__ import annotations

import io
import re

from pypdf import PdfReader

MAX_PAGES = 600


def normalise(text: str) -> str:
    """Whitespace-insensitive form used for every verbatim quote check."""
    text = text.replace("­", "").replace(" ", " ")
    return " ".join(text.split())


def read_pdf(data: bytes, with_spans: bool = False) -> list[dict]:
    """[{page, text, spans?}] where a span is [x, y, bold, text]. Raises ValueError on an unreadable file."""
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ValueError("the PDF is password protected")
        if len(reader.pages) > MAX_PAGES:
            raise ValueError(f"the PDF has more than {MAX_PAGES} pages")
        pages = []
        for number, page in enumerate(reader.pages, start=1):
            spans: list[list] = []

            def visit(text, cm, tm, font, size, spans=spans):
                if not text or not text.strip():
                    return
                x = cm[0] * tm[4] + cm[2] * tm[5] + cm[4]
                y = cm[1] * tm[4] + cm[3] * tm[5] + cm[5]
                name = str((font or {}).get("/BaseFont", ""))
                spans.append([round(x, 1), round(y, 1), "bold" in name.lower(), text.strip("\n")])

            text = page.extract_text(visitor_text=visit if with_spans else None) or ""
            entry = {"page": number, "text": text}
            if with_spans:
                entry["spans"] = spans
            pages.append(entry)
        return pages
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"the PDF could not be read ({type(exc).__name__})") from exc


def strip_furniture(pages: list[dict]) -> list[tuple[int, str]]:
    """(page, line) pairs without repeated headers, footers and page counters."""
    per_page = [(p["page"], [ln.strip() for ln in p["text"].splitlines() if ln.strip()]) for p in pages]
    seen: dict[str, int] = {}
    for _, lines in per_page:
        for key in {re.sub(r"\d+", "#", ln) for ln in lines[:3] + lines[-3:]}:
            seen[key] = seen.get(key, 0) + 1
    limit = max(3, len(per_page) // 2)
    repeated = {k for k, v in seen.items() if v >= limit}
    counter = re.compile(r"^(Part \d+ - )?Page \d+ of \d+$|^\d{1,3}$")
    return [(n, ln) for n, lines in per_page for i, ln in enumerate(lines)
            if not counter.match(ln)
            and not ((i < 3 or i >= len(lines) - 3) and re.sub(r"\d+", "#", ln) in repeated)]
