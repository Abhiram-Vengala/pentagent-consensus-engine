"""The normalised opportunity record. A missing value stays empty; nothing is filled in by guessing."""
from __future__ import annotations

import hashlib
import json
from datetime import date

from pydantic import BaseModel, Field


class Document(BaseModel):
    kind: str
    title: str
    url: str


class Opportunity(BaseModel):
    programme: str = "Horizon Europe"
    cluster: str = ""
    destination: str = ""
    destination_note: str = ""
    call_id: str = ""
    call_title: str = ""
    topic_id: str
    title: str = ""
    action_type: str = ""          # RIA | IA | CSA | COFUND | PCP | PPI | TMA | FPA | ""
    status: str = ""               # Forthcoming | Open | Closed | ""
    status_note: str = ""
    opening_date: str = ""         # ISO
    deadlines: list[str] = Field(default_factory=list)
    two_stage: bool = False
    lump_sum: bool = False
    budget_total: str = ""
    contribution_range: str = ""
    scope_text: str = ""
    expected_outcomes_text: str = ""
    conditions_text: str = ""
    topic_text: str = ""
    documents: list[Document] = Field(default_factory=list)
    source: str = ""
    source_url: str = ""
    source_sha256: str = ""
    source_pages: list[int] = Field(default_factory=list)
    fetched_at: str = ""
    content_sha256: str = ""

    def seal(self) -> "Opportunity":
        data = self.model_dump(exclude={"content_sha256", "fetched_at", "status", "status_note"})
        self.content_sha256 = hashlib.sha256(json.dumps(data, sort_keys=True).encode("utf-8")).hexdigest()
        return self

    def with_status(self, today: date | None = None) -> "Opportunity":
        """Status from the dates when the source gave none. Always says how it was obtained."""
        if self.status:
            return self
        today = today or date.today()
        opens = self.opening_date
        closes = max(self.deadlines) if self.deadlines else ""
        out = self.model_copy()
        if closes and closes < today.isoformat():
            out.status = "Closed"
        elif opens and opens > today.isoformat():
            out.status = "Forthcoming"
        elif opens and closes:
            out.status = "Open"
        if out.status:
            out.status_note = "derived from the dates in the source"
        return out
