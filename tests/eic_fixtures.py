"""SYNTHETIC EIC documents built in code. Invented text; nothing here comes from a real proposal."""
from __future__ import annotations

import io

from docx import Document

import casi_fixtures as fx

TOPIC = "HORIZON-EIC-2027-PATHFINDEROPEN-01"


def short_proposal(excellence_pages: int = 2, impact_pages: int = 1, headings: bool = True,
                   implementation: bool = False) -> bytes:
    def body(label, page):
        return [f"Synthetic {label} text on page {page}, line {n}, about an invented sensor idea."
                for n in range(1, 13)]

    pages = []
    for section, count in (("1. Excellence", excellence_pages), ("2. Impact", impact_pages)):
        for number in range(1, count + 1):
            lines = [(50, 800, section, True)] if number == 1 and headings else []
            lines += [(50, 760 - 14 * i, line, False) for i, line in enumerate(body(section[3:], number))]
            pages.append(lines)
    if implementation:
        pages.append([(50, 800, "3. Implementation", True), (50, 760, "Synthetic work plan line.", False)])
    return fx.pdf(pages)


def letter(number: int) -> bytes:
    return fx.pdf([[f"SYNTHETIC letter of commitment {number} SECRETLETTERWORD{number}"]])


def docx() -> bytes:
    out = io.BytesIO()
    document = Document()
    document.add_heading("1. Excellence", 1)
    document.add_paragraph("Synthetic text.")
    document.save(out)
    return out.getvalue()
