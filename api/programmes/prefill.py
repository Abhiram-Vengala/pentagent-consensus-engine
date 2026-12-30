"""What can be read from an EIC proposal PDF itself, so the user is not asked for it. Code only, no model.

A Portal PDF holds the administrative forms, then Part B, then sometimes a receipt page. Nothing here is a
judgement: a number that is not found stays unknown, and the user is asked.
"""
from __future__ import annotations

import io
import re

_LIST = re.compile(r"list of (participants|participating organi[sz]ations|beneficiaries)", re.I)
_ROW = re.compile(r"^\s*(\d{1,3})(?:\s*[.|)])?(?:\s+(?=\D)|\s*$)")
_PIC = re.compile(r"\bPIC\b[^\d]{0,40}(?<!\d)(\d{9})(?!\d)")
_BUDGET = re.compile(r"budget (for the proposal|table|summary|of the proposal)|^\s*3\s*[-–.]\s*budget\b|"
                     r"(detailed|lump[- ]sum|estimated) budget|requested (eu )?(grant|contribution)", re.I | re.M)
_AMOUNT = re.compile(r"(?<!\d)\d{1,3}(?:[ .,\u00a0]\d{3})+(?!\d)")
_ADMIN = re.compile(r"administrative forms|application forms|\bPIC\b[^\d]{0,40}\d{9}|list of participants|"
                    r"budget for the proposal", re.I)
_RECEIPT = re.compile(r"electronic receipt|e-receipt|digitally (signed|sealed)|digital (seal|signature)|"
                      r"this electronic document|proposal was submitted", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def pdf_pages(data: bytes) -> dict[int, str]:
    from pypdf import PdfReader
    pages = {}
    for number, page in enumerate(PdfReader(io.BytesIO(data)).pages, 1):
        try:
            pages[number] = page.extract_text() or ""
        except Exception:  # one unreadable page must not hide the rest
            pages[number] = ""
    return pages


def _listed(pages: dict[int, str]) -> int:
    """Longest run of rows numbered 1, 2, 3 ... under a list-of-participants heading."""
    best = 0
    for number, text in pages.items():
        for found in _LIST.finditer(text):
            expected = 1
            lines = (text[found.end():] + "\n" + pages.get(number + 1, "")).split("\n")
            for at, line in enumerate(lines):
                row = _ROW.match(line)
                if not row or int(row.group(1)) != expected:
                    continue
                # a number alone on its line is a row only when a name follows it, not a page number
                after = lines[at + 1] if at + 1 < len(lines) else ""
                if line.strip().rstrip(".|)") == row.group(1) and (
                        expected in (number, number + 1) or not re.match(r"\s*[^\W\d_]{2}", after)):
                    continue
                expected += 1
            best = max(best, expected - 1)
    return best


def organisations(pages: dict[int, str]) -> int | None:
    listed = _listed(pages)
    if 2 <= listed <= 200:
        return listed
    pics = {pic for text in pages.values() for pic in _PIC.findall(text)}
    return len(pics) if 2 <= len(pics) <= 200 else None


def has_budget(pages: dict[int, str]) -> bool:
    """A budget page: a budget heading together with several amounts."""
    return any(_BUDGET.search(text) and len(_AMOUNT.findall(text)) >= 3 for text in pages.values())


def read(data: bytes) -> dict:
    pages = pdf_pages(data)
    return {"organisations": organisations(pages), "budget_in_pdf": has_budget(pages)}


def is_admin(text: str) -> bool:
    return bool(_ADMIN.search(text))


def is_receipt(text: str) -> bool:
    return len(text) < 2000 and bool(_RECEIPT.search(text))


def without_emails(text: str) -> str:
    return _EMAIL.sub("[email removed]", text)
