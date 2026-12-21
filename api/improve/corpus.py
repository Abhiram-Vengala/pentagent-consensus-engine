"""The stored draft text of one version, and the rule for showing a quoted passage.

A passage is shown as a location only if it is really in the stored text (exact, or the same after
whitespace is tidied). Anything else stays unverified and is never shown as a quote.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

MIN_QUOTE_CHARS = 20
START_WORDS = 14
_ELLIPSIS = re.compile(r"\s*(?:\.\.\.|\u2026)\s*$")
_LEADING_ELLIPSIS = re.compile(r"^\s*(?:\.\.\.|\u2026)\s*")


def tidy(text: str) -> str:
    return " ".join(str(text or "").split())


def start_of(text: str, words: int = START_WORDS) -> str:
    parts = tidy(text).split()
    return " ".join(parts[:words]) + (" \u2026" if len(parts) > words else "")


@dataclass(frozen=True)
class Location:
    section_id: str
    section_title: str
    line: int
    paragraph: str  # the paragraph's own words, whitespace tidied; never shown in full in a plan

    @property
    def label(self) -> str:
        number = self.section_id[2:] if self.section_id.startswith("B-") else None
        if self.section_id.startswith("X-"):
            return "content outside the template's sections"
        head = f"Section {number}" if number else f"Section {self.section_id}"
        return f'{head} "{tidy(self.section_title)}"'

    @property
    def paragraph_start(self) -> str:
        return start_of(self.paragraph)


class Corpus:
    """Sections of a stored package: [{id, title, text}]. Lines of a section are its paragraphs."""

    def __init__(self, sections: list[dict]):
        self.sections = [{"id": str(s.get("id")), "title": str(s.get("title") or ""),
                          "lines": [tidy(x) for x in str(s.get("text") or "").split("\n") if tidy(x)]}
                         for s in sections if isinstance(s, dict)]

    def all_lines(self):
        for section in self.sections:
            for index, line in enumerate(section["lines"]):
                yield section, index, line

    def paragraph(self, section_id: str, line: int) -> str | None:
        for section in self.sections:
            if section["id"] == section_id and 0 <= line < len(section["lines"]):
                return section["lines"][line]
        return None

    def find(self, quote: str) -> Location | None:
        """The paragraph that holds the quote, or None. Short quotes are never accepted."""
        wanted = tidy(_LEADING_ELLIPSIS.sub("", _ELLIPSIS.sub("", str(quote or ""))))
        if len(wanted) < MIN_QUOTE_CHARS:
            return None
        for section, index, line in self.all_lines():
            if wanted in line:
                return Location(section["id"], section["title"], index, line)
        for section in self.sections:  # a quote that runs over a paragraph break
            joined = " ".join(section["lines"])
            at = joined.find(wanted)
            if at >= 0:
                position = 0
                for index, line in enumerate(section["lines"]):
                    if at < position + len(line) + 1:
                        return Location(section["id"], section["title"], index, line)
                    position += len(line) + 1
        return None

    def locate_line(self, section_id: str, line: int) -> Location | None:
        text = self.paragraph(section_id, line)
        if text is None:
            return None
        title = next(s["title"] for s in self.sections if s["id"] == section_id)
        return Location(section_id, title, line, text)

    def text(self) -> str:
        return "\n".join(line for _, _, line in self.all_lines())


def quotes_in(text: str) -> list[str]:
    """Quoted passages inside a finding (between quotation marks), for checking against the draft."""
    found = re.findall(r"\u201c([^\u201d]{%d,400})\u201d|\"([^\"]{%d,400})\"" % (MIN_QUOTE_CHARS, MIN_QUOTE_CHARS),
                       str(text or ""))
    return [a or b for a, b in found]
