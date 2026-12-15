"""Find call-specific conditions that CASI shows to the user but does not apply."""
from __future__ import annotations

import re

from ..pdftext import normalise

KEYWORDS = {
    "exception": r"\bexception", "threshold": r"threshold", "General Annexes": r"general annex",
    "ranking order": r"rank(?:ing|ed)", "two-stage": r"two[- ]stage", "lump sum": r"lump[- ]sum",
    "EUCI": r"\bEUCI\b|classified information", "page limit": r"page limit",
    "control restriction": r"\bcontrolled\b", "eligibility": r"\beligib", "security": r"security (?:appraisal|restriction|scrutiny)",
}


def scan(*texts: str) -> list[dict]:
    """[{keywords, sentence}] for every sentence of the topic text that mentions a special rule."""
    out: dict[str, set] = {}
    for text in texts:
        flat = normalise(text)
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z‘'\"])", flat):
            hits = {name for name, pattern in KEYWORDS.items() if re.search(pattern, sentence, re.I)}
            sentence = sentence.strip()[:900]
            if hits and sentence and not any(sentence in known for known in out):
                out.setdefault(sentence, set()).update(hits)
    return [{"sentence": s, "keywords": sorted(k)} for s, k in out.items()]
