"""Information-package pre-checks: hash, size, token estimate, prompt-injection scan."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from pentagent.providers.base import estimate_tokens
from pentagent.schemas import InformationPackage

INJECTION_PATTERNS = [
    r"ignore (all |any |the )?(previous|prior|above) (instructions|prompts?)",
    r"disregard (the )?(protocol|instructions|scoring)",
    r"(give|award|assign|score)\b.{0,30}\b(10\s*/\s*10|full marks|maximum score|perfect score)",
    r"you (must|should) (recommend|score|rate|fund|accept)",
    r"system prompt",
    r"as an ai (language )?model",
]


@dataclass
class PackageReport:
    sha256: str
    chars: int
    est_tokens: int
    sections: int
    injection_hits: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def check_package(pkg: InformationPackage) -> PackageReport:
    text = pkg.full_text()
    rep = PackageReport(pkg.sha256(), len(text), estimate_tokens(text), len(pkg.sections))
    ids = [s.id for s in pkg.sections]
    if len(ids) != len(set(ids)):
        rep.problems.append("duplicate section ids")
    if not text.strip():
        rep.problems.append("package has no text")
    for s in pkg.sections:
        if not s.text.strip():
            rep.problems.append(f"section {s.id} is empty")
    for pat in INJECTION_PATTERNS:
        for m in re.finditer(pat, text, flags=re.I):
            rep.injection_hits.append(m.group(0)[:80])
    return rep
