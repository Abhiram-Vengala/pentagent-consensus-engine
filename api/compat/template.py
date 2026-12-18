"""Required structure, derived from the template document that was fetched or uploaded.

Nothing here names a particular call's headings, table labels or pages. A requirement is only called
optional or conditional when a sentence of the template says so, and that sentence is kept as the quote.
"""
from __future__ import annotations

import re

from ..documents.extract import CAPTION, as_heading
from ..documents.layout import HINT, table_label
from .schema import TemplateSection, TemplateStructure, TemplateTable

OPTIONAL = re.compile(r"\boptional\b|please remove this section if not used|if you wish|may be omitted", re.I)
CONDITIONAL = re.compile(
    r"\bif applicable\b|\bwhere applicable\b|\bwhere relevant\b|\bif relevant\b|\bif they exceed\b|"
    r"\bonly (?:if|when|for)\b|\bin case of\b|\bfor topics using\b|\bif any\b|\bif there (?:is|are)\b|"
    r"\b(?:tasks?|work) to be subcontracted\b|"
    r"\bif (?:your|the) (?:proposal|project|consortium|topic|participant)\b", re.I)
# for a numbered section the cue must be about the section itself, not about one item inside it
ABOUT_SECTION = re.compile(r"\b(?:this|the following) (?:section|part|chapter)\b|^(?:only )?(?:if|where)\b|"
                           r"^(?:please )?complete this\b", re.I)
INFORMATIONAL = re.compile(r"\b(?:for (?:your )?information only|no input is (?:required|needed)|"
                           r"do not (?:fill|complete) (?:in )?this)\b", re.I)


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z(])|\n", text) if s.strip()]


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


def _best_chain(blocks: list[dict]) -> list[int]:
    starts = [i for i, b in enumerate(blocks) if b["type"] == "heading" and b["number"] == "1"]
    chains = [_chain(blocks, s) for s in starts]
    # longest wins; "Excellence" only breaks a tie
    return max(chains, key=lambda c: (len(c), blocks[c[0]]["text"].lower().startswith("excellence")), default=[])


def split_hint(title: str) -> tuple[str, str | None]:
    hints = [h.strip() for h in HINT.findall(title)]
    clean = HINT.sub("", title)
    open_bracket = re.search(r"\s*[\[(](?:e\.g\.|max|optional)[^\])]*$", clean, re.I)
    if open_bracket:
        hints.append(open_bracket.group().strip())
        clean = clean[:open_bracket.start()]
    return clean.strip(" :–-"), " ".join(hints) or None


def _classify(title_hint: str, sentences: list[str], whole_span: bool) -> tuple[str, str | None, str]:
    """(requirement, condition, quote)."""
    for text in [title_hint, *sentences]:
        if text and OPTIONAL.search(text) and (whole_span or text == title_hint or ABOUT_SECTION.search(text)):
            return "optional", None, text
    for text in sentences:
        if CONDITIONAL.search(text) and (whole_span or ABOUT_SECTION.search(text)) \
                and not re.search(r"\bcolumn\b", text, re.I):
            return "conditional", text, text
    if not whole_span:
        for text in sentences:
            if INFORMATIONAL.search(text):
                return "informational", None, text
    return "mandatory", None, ""


def structure(extracted: dict, template_sha256: str = "") -> dict:
    blocks = extracted["blocks"]
    chain = _best_chain(blocks)
    if len(chain) < 3:  # numbered headings set in body text
        blocks = [as_heading(b) for b in blocks]
        chain = _best_chain(blocks)

    sections = []
    for position, index in enumerate(chain):
        end = chain[position + 1] if position + 1 < len(chain) else len(blocks)
        body = []
        for block in blocks[index + 1:end]:
            if block["type"] == "caption":
                break
            if block["type"] in ("paragraph", "list", "heading", "table"):
                body.append(block)
        block = blocks[index]
        title, hint = split_hint(block["text"])
        guidance = [b["text"] for b in body]
        instruction = " ".join(guidance)[:1500]
        requirement, condition, quote = _classify(hint or "", _sentences(instruction), False)
        sections.append(TemplateSection(
            number=block["number"], title=title, level=block["number"].count(".") + 1, page=block.get("page"),
            instruction_text=instruction, guidance=guidance, requirement=requirement, condition_text=condition,
            page_hint=hint, source_quote=quote or (guidance[0][:300] if guidance else ""),
            source_page=block.get("page"), source="quoted" if quote else "default",
            optional=requirement == "optional"))

    tables: dict[str, TemplateTable] = {}
    captions = []
    for position, block in enumerate(blocks):
        if block["type"] not in ("caption", "paragraph", "list") or not CAPTION.match(block["text"]):
            continue
        label = table_label(block["text"])
        if label:
            captions.append((position, label, block))
    for position, label, block in captions:
        # the sentence just before the caption, and everything up to the next caption or heading
        before = _sentences(blocks[position - 1]["text"])[-1:] if position and \
            blocks[position - 1]["type"] in ("paragraph", "list") else []
        if before and not re.search(r"\b(?:provide|describe|complete|table|list|justify|fill)\b|\bif\b",
                                    before[0], re.I):
            before = []
        after = []
        for following in blocks[position + 1:]:
            if following["type"] in ("heading", "caption") or CAPTION.match(following["text"]):
                break
            after.append(following["text"])
        # a sentence that introduces the next table belongs to it, not to this one
        next_is_caption = position + 1 + len(after) < len(blocks) and \
            blocks[position + 1 + len(after)]["type"] != "heading"
        own = _sentences(" ".join(after)[:1200])
        if next_is_caption and own and (OPTIONAL.search(own[-1]) or CONDITIONAL.search(own[-1])):
            own = own[:-1]
        requirement, condition, quote = _classify("", before + [block["text"]] + own, True)
        section = next((s.number for s, i in reversed(list(zip(sections, chain))) if i < position), None)
        table = TemplateTable(number=label, title=block["text"][:200], requirement=requirement,
                              condition_text=condition, source_quote=quote or block["text"][:200],
                              page=block.get("page"), section=section,
                              source="quoted" if quote else "default", optional=requirement == "optional")
        if label not in tables or (tables[label].source == "default" and quote):
            tables[label] = table

    full = " ".join(b["text"] for b in blocks)
    limit = re.search(r"(?:should not be longer than|must not exceed|limit(?:ed)? (?:of|to|is))\s*(\d{2,3})\s*pages",
                      full, re.I)
    # the number nearest to "lump sum": in "40 pages, or 45 pages for lump sum topics" it is 45
    lump = re.search(r"(\d{2,3})\s*pages(?:(?!\d{2,3}\s*pages)[^.]){0,80}?lump[- ]sum|"
                     r"lump[- ]sum[^.]{0,80}?(\d{2,3})\s*pages", full, re.I)
    version = re.search(r"\bVersion\s+(\d+(?:\.\d+)*)", full)
    confidence = round(min(1.0, len(sections) / 6), 2) if len(sections) >= 3 else 0.0
    return TemplateStructure(
        sections=sections, tables=sorted(tables.values(), key=lambda t: t.number),
        page_limit=int(limit.group(1)) if limit else None,
        page_limit_lump_sum=int(lump.group(1) or lump.group(2)) if lump else None,
        template_sha256=template_sha256, version=version.group(1) if version else None,
        parse_confidence=confidence,
        notes=[] if confidence else ["Fewer than three numbered headings could be read."]).model_dump()
