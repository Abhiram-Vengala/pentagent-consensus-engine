"""Required structure, derived from the template document that was fetched or uploaded."""
from __future__ import annotations

import re

from ..documents.extract import CAPTION

OPTIONAL = re.compile(r"\boptional\b|only (?:if|when|for|applicable)|\bif (?:relevant|applicable)\b", re.I)


def _key(number: str) -> list[int]:
    return [int(p) for p in number.split(".")]


def _chain(blocks: list[dict], start: int) -> list[int]:
    """Indices of headings that continue the numbering 1, 1.1, 1.2, 2, ... from ``start``."""
    chosen = [start]
    current = _key(blocks[start]["number"])
    for i in range(start + 1, len(blocks)):
        block = blocks[i]
        if block["type"] != "heading" or not block["number"]:
            continue
        key = _key(block["number"])
        next_top = key == [current[0] + 1]
        child = len(key) > 1 and key[0] == current[0] and key > current and \
            (len(key) == 2 and key[1] <= (current[1] if len(current) > 1 else 0) + 2 or len(key) > 2)
        if next_top or child:
            chosen.append(i)
            current = key
    return chosen


def structure(extracted: dict) -> dict:
    blocks = extracted["blocks"]
    starts = [i for i, b in enumerate(blocks) if b["type"] == "heading" and b["number"] == "1"]
    excellence = [i for i in starts if blocks[i]["text"].lower().startswith("excellence")]
    chain: list[int] = []
    for start in excellence or starts:
        candidate = _chain(blocks, start)
        if len(candidate) > len(chain):
            chain = candidate

    sections = []
    for position, index in enumerate(chain):
        end = chain[position + 1] if position + 1 < len(chain) else len(blocks)
        body = blocks[index + 1:end]
        block = blocks[index]
        guidance = [b["text"] for b in body if b["type"] in ("paragraph", "list", "heading")]
        sections.append({
            "number": block["number"], "title": block["text"], "level": block["number"].count(".") + 1,
            "page": block["page"], "guidance": guidance,
            "optional": bool(OPTIONAL.search(block["text"])
                             or (guidance and re.search(r"\boptional\b", " ".join(guidance[:2]), re.I))),
        })

    tables: dict[str, dict] = {}
    for position, block in enumerate(blocks):
        found = CAPTION.match(block["text"]) if block["type"] != "table" else None
        if not found:
            continue
        number = found.group(1).replace(" ", "").lower()
        around = " ".join(b["text"] for b in blocks[max(0, position - 1):position + 2])
        entry = tables.setdefault(number, {"number": number, "title": block["text"][:160], "optional": False,
                                           "page": block["page"]})
        entry["optional"] = entry["optional"] or bool(OPTIONAL.search(around))

    full = " ".join(b["text"] for b in blocks)
    limit = re.search(r"(?:should not be longer than|must not exceed|limit(?:ed)? (?:of|to|is))\s*(\d{2,3})\s*pages",
                      full, re.I)
    # the number nearest to "lump sum": in "40 pages, or 45 pages for lump sum topics" it is 45
    lump = re.search(r"(\d{2,3})\s*pages(?:(?!\d{2,3}\s*pages)[^.]){0,80}?lump[- ]sum|"
                     r"lump[- ]sum[^.]{0,80}?(\d{2,3})\s*pages", full, re.I)
    return {
        "sections": sections, "tables": sorted(tables.values(), key=lambda t: t["number"]),
        "page_limit": int(limit.group(1)) if limit else None,
        "page_limit_lump_sum": int(lump.group(1) or lump.group(2)) if lump else None,
    }
