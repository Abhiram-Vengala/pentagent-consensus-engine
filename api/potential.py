"""The estimated potential score: the Chair's estimate per criterion, the arithmetic in code.

The Chair adds one line to its existing answer (no extra model call). It is a model's estimate of what the
scores could be if the fixable weaknesses were fixed, never an official or a validated figure.
"""
from __future__ import annotations

import json
import re

CHAIR_PROMPT = "chair_potential_v1.0.md"
MARK = "POTENTIAL_SCORES"
_LINE = re.compile(MARK + r"\s*:?\s*(\{[^{}]*\})")


def strip_report(page: str) -> str:
    """The engine's own HTML report, when shown; the sealed file on disk is not changed."""
    return re.sub(r"(<li>\s*)?" + MARK + r"\s*:?\s*\{[^{}<]*\}(\s*</li>)?", "", page)


def take(consensus: dict) -> dict[str, float]:
    """The Chair's estimate, removed from the text the user reads. Empty when it gave none."""
    chair = consensus.get("chair") if isinstance(consensus.get("chair"), dict) else {}
    out = chair.get("output") if isinstance(chair.get("output"), dict) else chair
    found: dict[str, float] = {}

    def strip(text: str) -> str:
        for match in _LINE.finditer(text):
            try:
                values = json.loads(match.group(1))
            except ValueError:
                continue
            found.update({k: float(v) for k, v in values.items()
                          if isinstance(v, (int, float)) and not isinstance(v, bool)})
        return _LINE.sub("", text).strip()

    for key, value in list(out.items()):
        if isinstance(value, str) and MARK in value:
            out[key] = strip(value)
        elif isinstance(value, list) and any(isinstance(v, str) and MARK in v for v in value):
            cleaned = [strip(v) if isinstance(v, str) else v for v in value]
            out[key] = [v for v in cleaned if v != ""]
    return found


def estimate(chair: dict[str, float], current: dict[str, float], total: float | None, scale: dict,
             weights: dict[str, float]) -> dict | None:
    """``weights`` says how one criterion point moves the total (EIC weight, 1 for a sum, 1/n for a mean).

    Never below the current score, never above the scale. A criterion the Chair left out stays as it is.
    """
    if total is None or not current or not any(k in chair for k in current):
        return None
    top, step = float(scale["max"]), float(scale.get("step") or 0.5)
    gain = 0.0
    for axis, now in current.items():
        value = chair.get(axis, now)
        value = min(top, max(now, round(value / step) * step))
        gain += weights.get(axis, 0) * (value - now)
    ceiling = top * sum(weights.values())
    return {"total": round(min(ceiling, total + gain), 2)}
