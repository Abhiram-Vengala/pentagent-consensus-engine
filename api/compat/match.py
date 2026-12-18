"""Match template sections to draft headings, in document order.

Confidence is a fixed rule, not a probability:
  manual 1.0 | exact title 1.0 (same number) or 0.95 | one title starts with the other 0.9 or 0.85 |
  fuzzy 0.95 x similarity (>= 0.85) | same number between matched neighbours 0.5.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from ..documents.layout import HINT

FUZZY = 0.85
NUMBER_FLOOR = 0.5
STOP = set("the and for with of to a an in on as by be is are or that this will which its their from".split())


def norm(title: str) -> str:
    title = HINT.sub("", title).replace("’", "'")
    title = re.sub(r"^\s*section\s+", "", title, flags=re.I)
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", title.lower().replace("'", "")).split())


def ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, norm(a), norm(b), autojunk=False).ratio()


def candidates(blocks: list[dict]) -> list[dict]:
    """Blocks that could be a section heading, in document order."""
    out = []
    for block in blocks:
        if block["type"] == "heading":
            out.append({"block": block, "number": None if block.get("synthesised") else block.get("number"),
                        "title": block["text"], "weak": False})
        elif block.get("strength") == "weak":
            out.append({"block": block, "number": block["heading_number"], "title": block["heading_title"],
                        "weak": True})
    return out


def score(section: dict, candidate: dict) -> tuple[str, float] | None:
    """(match_type, confidence) of one heading for one template section."""
    wanted, found = norm(section["title"]), norm(candidate["title"])
    number = candidate["number"]
    same = number == section["number"]
    if not wanted or not found:
        return None
    if wanted == found:
        return "exact", 1.0 if same else 0.95
    short_one = len(wanted.split()) == 1 and not same and number is not None
    if found.startswith(wanted + " ") and (len(wanted.split()) >= 2 or len(wanted) >= 6) and not short_one:
        return "prefix", 0.9 if same else 0.85
    if wanted.startswith(found + " ") and (len(found.split()) >= 2 or len(found) >= 10):
        return "prefix", 0.9 if same else 0.85
    if candidate["weak"]:  # a numbered list item only counts when it carries the template's title
        return None
    similarity = ratio(section["title"], candidate["title"])
    if similarity >= FUZZY and (number is None or same):
        return "fuzzy", round(0.95 * similarity, 2)
    shared = (set(wanted.split()) & set(found.split())) - STOP
    if same and candidate["block"].get("level") == section["level"] and (similarity >= NUMBER_FLOOR or shared):
        return "number_context", 0.5
    return None


def _align(table: list[list]) -> dict[int, int]:
    """Best set of (section, candidate) pairs that keeps both in order. table[i][j] is None or a weight."""
    rows, cols = len(table), len(table[0]) if table else 0
    best = [[0.0] * (cols + 1) for _ in range(rows + 1)]
    for i in range(rows - 1, -1, -1):
        for j in range(cols - 1, -1, -1):
            value = max(best[i + 1][j], best[i][j + 1])
            if table[i][j] is not None:
                value = max(value, table[i][j] + best[i + 1][j + 1])
            best[i][j] = value
    pairs, i, j = {}, 0, 0
    while i < rows and j < cols:
        # take the pair as early as it is optimal, so the real heading beats a later repeat
        if table[i][j] is not None and abs(best[i][j] - (table[i][j] + best[i + 1][j + 1])) < 1e-9:
            pairs[i] = j
            i, j = i + 1, j + 1
        elif abs(best[i][j] - best[i][j + 1]) < 1e-9:
            j += 1
        else:
            i += 1
    return pairs


def match(sections: list[dict], blocks: list[dict], manual: dict | None = None) -> list[dict]:
    """One result per template section. ``manual`` maps a section number to a block index, or to None
    when the user marked the section as not applicable."""
    manual = manual or {}
    found = candidates(blocks)
    by_index = {b["index"]: b for b in blocks}
    chosen: dict[int, tuple[dict, str, float]] = {}
    used: set[int] = set()
    for i, section in enumerate(sections):
        index = manual.get(section["number"])
        if index is not None and index in by_index:
            chosen[i] = (by_index[index], "manual", 1.0)
            used.add(index)
    free = [i for i, s in enumerate(sections) if s["number"] not in manual and i not in chosen]
    pool = [c for c in found if c["block"]["index"] not in used]
    scores = [[score(sections[i], c) for c in pool] for i in free]

    # words that follow each candidate before the next one: a contents-list entry has almost none
    starts = [c["block"]["index"] for c in pool] + [10 ** 9]
    followed = {c["block"]["index"]: sum(len(b["text"].split()) for b in blocks
                                         if starts[n] < b["index"] < starts[n + 1])
                for n, c in enumerate(pool)}

    def weight(cell, candidate):
        if cell is None:
            return None
        block = candidate["block"]
        strong = block.get("strength") == "strong"
        return cell[1] + (0.02 if strong else 0.0) + (0.01 if followed[block["index"]] >= 30 else 0.0)

    table = [[weight(cell, pool[j]) for j, cell in enumerate(row)] for row in scores]
    for row, column in _align(table).items():
        kind, confidence = scores[row][column]
        chosen[free[row]] = (pool[column]["block"], kind, confidence)
        used.add(pool[column]["block"]["index"])

    # a number-only match is kept only when the headings around it agree
    for i in sorted(chosen):
        block, kind, _ = chosen[i]
        if kind != "number_context":
            continue
        before = [chosen[k][0]["index"] for k in chosen if k < i]
        after = [chosen[k][0]["index"] for k in chosen if k > i]
        if not before or max(before) > block["index"] or (after and min(after) < block["index"]):
            used.discard(block["index"])
            del chosen[i]

    # sections that are really out of order: a strong title match anywhere else
    for row, i in enumerate(free):
        if i in chosen:
            continue
        options = [(cell[1], -j, cell) for j, cell in enumerate(scores[row])
                   if cell and cell[0] in ("exact", "prefix", "fuzzy") and pool[j]["block"]["index"] not in used]
        if options:
            _, minus, (kind, confidence) = max(options)
            chosen[i] = (pool[-minus]["block"], kind, confidence)
            used.add(pool[-minus]["block"]["index"])

    out = []
    for i, section in enumerate(sections):
        block, kind, confidence = chosen.get(i, (None, None, 0.0))
        number = None if block is None else block.get("heading_number", block.get("number"))
        title = None if block is None else block.get("heading_title", block["text"])
        out.append({
            "number": section["number"], "title": section["title"], "level": section["level"],
            "optional": section["optional"], "requirement": section.get("requirement", "mandatory"),
            "matched": block is not None, "match_type": kind, "confidence": confidence,
            "not_applicable": section["number"] in manual and manual[section["number"]] is None,
            "draft_block": block["index"] if block else None, "draft_title": title[:300] if title else None,
            "draft_number": number, "draft_page": block["page"] if block else None,
            "evidence": {"page": block["page"], "excerpt": (block.get("raw_line") or block["text"])[:300],
                         "run_in": bool(block.get("run_in"))} if block else None})
    return out


def out_of_order(sections: list[dict]) -> set[str]:
    """Sections outside the longest run that keeps the template's order."""
    items = [(s["number"], s["draft_block"]) for s in sections if s["matched"]]
    best: list[list[str]] = []
    for i, (number, block) in enumerate(items):
        prior = max((best[j] for j in range(i) if items[j][1] < block), key=len, default=[])
        best.append(prior + [number])
    keep = set(max(best, key=len, default=[]))
    return {n for n, _ in items} - keep
