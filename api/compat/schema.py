"""What a template requires, as read from the template itself."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

Requirement = Literal["mandatory", "optional", "conditional", "informational"]


class TemplateSection(BaseModel):
    number: str
    title: str
    level: int
    page: int | None = None
    instruction_text: str = ""
    guidance: list[str] = []
    requirement: Requirement = "mandatory"
    condition_text: str | None = None
    page_hint: str | None = None
    source_quote: str = ""
    source_page: int | None = None
    source: Literal["quoted", "default"] = "default"
    optional: bool = False


class TemplateTable(BaseModel):
    number: str  # the label, e.g. 3.1b
    title: str  # the caption as written
    requirement: Requirement = "mandatory"
    condition_text: str | None = None
    source_quote: str = ""
    page: int | None = None
    section: str | None = None
    source: Literal["quoted", "default"] = "default"
    optional: bool = False


class TemplateStructure(BaseModel):
    sections: list[TemplateSection] = []
    tables: list[TemplateTable] = []
    page_limit: int | None = None
    page_limit_lump_sum: int | None = None
    template_sha256: str = ""
    version: str | None = None
    parse_confidence: float = 0.0
    notes: list[str] = []
