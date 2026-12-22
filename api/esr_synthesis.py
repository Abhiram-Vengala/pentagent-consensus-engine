"""Turns what five reviewers and the Chair stored into one short, consolidated assessment per criterion.

This is plain code, not a model: nothing is called, rewritten or invented. It reads the reviewers' sentences,
joins the ones that say the same thing (across reviewers and across criteria), sorts them into strengths,
weaknesses and improvement areas, and keeps the best-supported ones. A sentence is shown the way a reviewer
wrote it (first letter capitalised, a leading "However," removed). The count of reviewers behind a point
decides what is kept; the full reviewer-by-reviewer text goes to the audit report.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

SAME = 0.65          # two sentences this alike are treated as one point
MAX_PARAGRAPHS = 6   # per criterion, including a note on a real disagreement

_ABBREV = ("e.g.", "i.e.", "et al.", "vs.", "cf.", "approx.", "no.", "fig.", "etc.")
_META = re.compile(
    r"\b(cited|quoted|selected|supporting) (passage|evidence|text|excerpt|quote)s?\b|main supporting evidence"
    r"|reflected by this score|this score reflects|\bgiven this score\b|^(as an ai|i |we assessed)", re.I)
_LEAD = re.compile(r"^(however|furthermore|moreover|in addition|additionally|therefore|thus|overall|also|"
                   r"nevertheless|nonetheless|but|and)\s*,?\s+", re.I)
_NEGATIVE = re.compile(
    r"\b(not|no|lack\w*|missing|unclear|insufficient\w*|weak\w*|unconvincing|uneven|inadequate\w*|limited|"
    r"absent|fails?|failed|poor\w*|vague|unjustified|unsupported|unproven|risk\w*|concern\w*|gap\w*|"
    r"incomplete|undermin\w+|superficial|generic|unrealistic|but)\b|n't\b", re.I)
_STOP = set("the a an and or of to in on for with by is are was were be been this that these those it its as at from "
            "which their there than then also into over under such not has have had will would can could should "
            "may might more most very any all some each both other".split())


def tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP and (len(w) > 2 or w.isdigit())}


def similarity(left: str, right: str) -> float:
    a, b = " ".join(left.lower().split()), " ".join(right.lower().split())
    ta, tb = tokens(a), tokens(b)
    jaccard = len(ta & tb) / len(ta | tb) if ta and tb else 0.0
    score = max(SequenceMatcher(None, a, b, autojunk=False).ratio(), jaccard)
    if set(re.findall(r"\d+", a)) != set(re.findall(r"\d+", b)):   # "Weakness 1" and "Weakness 2" differ
        score = min(score, 0.5)
    return score


def sentences(text: str) -> list[str]:
    """Split on sentence ends; abbreviations such as e.g. do not end a sentence."""
    protected = " ".join(str(text or "").split())
    for index, abbreviation in enumerate(_ABBREV):
        protected = re.sub(re.escape(abbreviation), f"\x00{index}\x00", protected, flags=re.I)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z\u201c\"(\[])", protected)
    out = []
    for part in parts:
        part = re.sub(r"\x00(\d+)\x00", lambda m: _ABBREV[int(m.group(1))], part).strip()
        if part:
            out.append(part)
    return out


def tidy(sentence: str) -> str:
    """The sentence as a reviewer wrote it, without a leading connective and with a full stop."""
    text = " ".join(sentence.split())
    stripped = _LEAD.sub("", text, count=1)
    if stripped and stripped != text:
        text = stripped[0].upper() + stripped[1:]
    if text and text[-1] not in ".!?\u201d\"":
        text += "."
    return text


def polarity(sentence: str) -> str:
    return "weakness" if _NEGATIVE.search(sentence) else "strength"


@dataclass
class Point:
    text: str
    kind: str                        # strength | weakness | improvement | risk
    who: set = field(default_factory=set)
    order: int = 0

    @property
    def support(self) -> int:
        return len(self.who)


def candidates(pairs: list[tuple[str, str, str | None]]) -> list[Point]:
    """pairs: (reviewer label, text, forced kind or None). Returns the merged points, best supported first."""
    points: list[Point] = []
    order = 0
    for label, text, forced in pairs:
        for raw in sentences(text):
            if _META.search(raw) or len(raw.split()) < 4:
                continue
            clean = tidy(raw)
            kind = forced or polarity(raw)
            for point in points:
                if point.kind == kind and similarity(point.text, clean) >= SAME:
                    point.who.add(label)
                    if len(clean) < len(point.text) and len(clean.split()) >= 6:
                        point.text = clean          # the shorter wording of the same point reads better
                    break
            else:
                points.append(Point(clean, kind, {label}, order))
                order += 1
    points.sort(key=lambda p: (-p.support, p.order))
    return points


def assign(text: str, criteria: list[dict]) -> int | None:
    """Index of the criterion a loose reviewer point belongs to, only when one fits clearly better than the rest."""
    scores = []
    for index, criterion in enumerate(criteria):
        wanted = tokens(" ".join([criterion["name"], *criterion.get("aspects", [])]))
        scores.append((len(tokens(text) & wanted), index))
    scores.sort(reverse=True)
    if scores and scores[0][0] >= 2 and (len(scores) == 1 or scores[0][0] > scores[1][0]):
        return scores[0][1]
    return None


def spread(known: dict[str, float], scale_max: Any) -> float:
    return (max(known.values()) - min(known.values())) if known else 0.0


def is_material(known: dict[str, float], entry: dict, scale_max: Any, chair_items: list[dict]) -> bool:
    """A disagreement is reported only when it can change the outcome."""
    if any(item.get("resolved") is False for item in chair_items):
        return True
    n_below = entry.get("n_below")
    if isinstance(n_below, int) and entry.get("median_meets") is True and n_below > 0:
        return True
    threshold = entry.get("threshold")
    if entry.get("median_meets") is False and threshold is not None and any(v >= threshold for v in known.values()):
        return True
    try:
        limit = 0.3 * float(scale_max) if scale_max else 1.5
    except (TypeError, ValueError):
        limit = 1.5
    return spread(known, scale_max) >= limit


def compose(points: list[Point], improvements: list[Point], extra: list[str], room: int = MAX_PARAGRAPHS) -> list[tuple[str, str]]:
    """Up to ``room`` (kind, text) paragraphs: strengths first, then weaknesses, then one improvement area."""
    strengths = [p for p in points if p.kind == "strength"][:2]
    weaknesses = [p for p in points if p.kind == "weakness"][:3]
    improvement = improvements[:1]
    room -= len(extra)
    chosen = strengths + weaknesses + improvement
    while len(chosen) > max(room, 0):
        # drop the least supported, latest point first, but keep one strength and one weakness if they exist
        spare = [p for p in chosen if (p.kind == "strength" and len(strengths) > 1) or
                 (p.kind == "weakness" and len(weaknesses) > 1) or p.kind == "improvement"] or chosen
        drop = min(spare, key=lambda p: (p.support, -p.order))
        chosen.remove(drop)
        for bucket in (strengths, weaknesses, improvement):
            if drop in bucket:
                bucket.remove(drop)
    ordered = [p for p in chosen if p.kind == "strength"] + [p for p in chosen if p.kind == "weakness"] + \
              [p for p in chosen if p.kind == "improvement"]
    return [(p.kind, p.text) for p in ordered] + [("note", t) for t in extra]
