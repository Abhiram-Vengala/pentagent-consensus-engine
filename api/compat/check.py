"""Deterministic structure check of a draft against the template and the framework's criteria."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from ..pdftext import normalise

MIN_WORDS = 30
FUZZY = 0.85
DISCLAIMER = ("This checks structure against the template and the criteria's sections only. "
              "It says nothing about the quality or likely score of the proposal.")
STOP = set("the and for with of to a an in on as by be is are or that this will which its their from how "
           "what each where including project proposed work quality extent appropriate".split())


def _norm(title: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", title.lower()).split())


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, _norm(a), _norm(b), autojunk=False).ratio()


def _words(text: str) -> set[str]:
    return {w[:7] for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in STOP}


def _span(blocks: list[dict], index: int, level: int) -> list[dict]:
    """Blocks of a section: up to the next heading at the same or a higher level."""
    out = []
    for block in blocks[index + 1:]:
        if block["type"] == "heading" and block["level"] <= level:
            break
        out.append(block)
    return out


def match_sections(template: dict, blocks: list[dict]) -> list[dict]:
    headings = [b for b in blocks if b["type"] == "heading"]
    candidates = []
    for t_index, section in enumerate(template["sections"]):
        for block in headings:
            ratio = _ratio(section["title"], block["text"])
            same_number = block["number"] == section["number"] and not block.get("synthesised")
            if _norm(section["title"]) == _norm(block["text"]):
                rank, kind = 3 + same_number, "exact"
            elif same_number and ratio >= 0.5:
                rank, kind = 2 + ratio, "number"
            elif ratio >= FUZZY:
                rank, kind = 1 + ratio, "fuzzy"
            elif same_number and block["level"] == section["level"]:
                rank, kind = ratio, "number_only"
            else:
                continue
            candidates.append((rank, -t_index, -block["index"], t_index, block, kind))
    matched: dict[int, tuple] = {}
    used: set[int] = set()
    for *_, t_index, block, kind in sorted(candidates, key=lambda c: c[:3], reverse=True):
        if t_index not in matched and block["index"] not in used:
            matched[t_index] = (block, kind)
            used.add(block["index"])
    out = []
    for t_index, section in enumerate(template["sections"]):
        block, kind = matched.get(t_index, (None, None))
        words = 0
        if block:
            words = sum(len(b["text"].split()) for b in _span(blocks, block["index"], block["level"])
                        if b["type"] != "heading")
        out.append({"number": section["number"], "title": section["title"], "level": section["level"],
                    "optional": section["optional"], "matched": block is not None, "match_type": kind,
                    "draft_block": block["index"] if block else None,
                    "draft_title": block["text"] if block else None,
                    "draft_page": block["page"] if block else None, "word_count": words})
    return out


def _out_of_order(sections: list[dict]) -> set[str]:
    """Sections outside the longest run that keeps the template's order."""
    items = [(s["number"], s["draft_block"]) for s in sections if s["matched"]]
    best: list[list[str]] = []
    for i, (number, block) in enumerate(items):
        prior = max((best[j] for j in range(i) if items[j][1] < block), key=len, default=[])
        best.append(prior + [number])
    keep = set(max(best, key=len, default=[]))
    return {n for n, _ in items} - keep


def _criterion_for(title: str, criteria: list[dict]) -> str | None:
    for criterion in criteria:
        name, text = _norm(criterion["name"]), _norm(title)
        if text and (name.startswith(text) or text.startswith(name) or _ratio(name, text) >= 0.7
                     or (criterion["id"] == "implementation" and "implementation" in text)):
            return criterion["id"]
    return None


def check(template: dict, draft: dict, criteria: list[dict], *, is_pdf: bool,
          page_limit: int | None, page_limit_source: str, min_words: int = MIN_WORDS) -> dict:
    blocks = draft["blocks"]
    issues: list[dict] = []

    def add(code, severity, message, suggestion, template_ref="", block=None):
        entry = None
        if block is not None:
            entry = {"block": block["index"], "page": block["page"], "excerpt": block["text"][:300]}
        template_excerpt = ""
        section = next((s for s in template["sections"] if s["number"] == template_ref), None)
        if section:
            template_excerpt = " ".join([f"{section['number']} {section['title']}.", *section["guidance"]])[:600]
        issues.append({"code": code, "severity": severity, "message": message, "suggestion": suggestion,
                       "template_ref": template_ref, "template_excerpt": template_excerpt, "draft_ref": entry})

    stats = draft["stats"]
    if stats["words"] < 20 or stats["printable_ratio"] < 0.9:
        add("UNREADABLE_CONTENT", "action_required", "The draft has almost no readable text.",
            "Export the document again with selectable text.")
    parseable = len(template["sections"]) >= 3
    if not parseable:
        add("TEMPLATE_UNPARSEABLE", "action_required",
            "Fewer than three numbered headings could be read from the template.",
            "Upload the official Part B template as a .docx file.")

    sections = match_sections(template, blocks) if parseable else []
    by_index = {b["index"]: b for b in blocks}
    for section in sections:
        label = f"{section['number']} {section['title']}"
        block = by_index.get(section["draft_block"])
        if not section["matched"]:
            if not section["optional"]:
                add("SECTION_MISSING", "action_required", f"Template section '{label}' was not found.",
                    "Add the section with the template's number and title.", section["number"])
            continue
        if _norm(section["draft_title"]) != _norm(section["title"]):
            add("SECTION_RENAMED", "warning", f"'{label}' appears as '{section['draft_title']}'.",
                "Use the template's title.", section["number"], block)
        if section["word_count"] < min_words and not section["optional"]:
            add("SECTION_EMPTY", "action_required",
                f"'{label}' has {section['word_count']} words (minimum {min_words}).",
                "Write the content of this section.", section["number"], block)
    for number in sorted(_out_of_order(sections)):
        section = next(s for s in sections if s["number"] == number)
        add("SECTION_OUT_OF_ORDER", "warning", f"'{number} {section['title']}' is not in the template's order.",
            "Follow the order of the template.", number, by_index[section["draft_block"]])
    if parseable:
        used = {s["draft_block"] for s in sections}
        levels = {s["level"] for s in sections}
        for block in blocks:
            if block["type"] == "heading" and block["index"] not in used and block["level"] in levels:
                add("SECTION_EXTRA", "warning", f"Heading '{block['text']}' is not in the template.",
                    "Check that it belongs inside a template section.", "", block)

    guidance = [normalise(g).lower() for s in template["sections"] for g in s["guidance"] if len(g) >= 60]
    left = 0
    for block in blocks:
        if block["type"] not in ("paragraph", "list") or len(block["text"]) < 60 or left >= 20:
            continue
        text = normalise(block["text"]).lower()
        for sample in guidance:
            if 0.8 <= len(text) / len(sample) <= 1.25:
                matcher = SequenceMatcher(None, text, sample, autojunk=False)
                if matcher.quick_ratio() >= 0.9 and matcher.ratio() >= 0.9:
                    left += 1
                    add("INSTRUCTIONS_LEFT", "warning", "Template guidance text is still in the draft.",
                        "Delete the instruction and write your own text.", "", block)
                    break

    captions = {m.group(1).replace(" ", "").lower() for b in blocks if b["type"] != "table"
                for m in [re.match(r"^Table\s+(\d+\.\d+\s?[a-z]?)\b", b["text"], re.I)] if m}
    all_text = _norm(" ".join(b["text"] for b in blocks))
    for table in template["tables"]:
        title = _norm(re.sub(r"^Table\s+\d+\.\d+\s?[a-z]?\s*[:.–-]?", "", table["title"], flags=re.I))
        if table["number"] in captions or (len(title) > 12 and title in all_text):
            continue
        add("TABLE_MISSING", "warning" if table["optional"] else "action_required",
            f"Table {table['number']} was not found" + (" (only needed in some cases)." if table["optional"] else "."),
            f"Add the table with its caption: {table['title']}")

    if page_limit:
        if not is_pdf:
            add("PAGE_LIMIT_UNVERIFIED", "warning",
                f"The limit is {page_limit} pages ({page_limit_source}); a .docx page count cannot be computed.",
                "Upload a PDF to have the page count checked.")
        elif stats["pages"] > page_limit:
            add("PAGE_LIMIT_EXCEEDED", "action_required",
                f"The PDF has {stats['pages']} pages; the limit is {page_limit} ({page_limit_source}).",
                "Shorten the proposal.")
    else:
        add("PAGE_LIMIT_UNVERIFIED", "warning", "No page limit was found in the template or the annexes.",
            "Check the call's page limit yourself.")

    # ---- link to the framework ------------------------------------------------
    mapping: dict[str, list[dict]] = {c["id"]: [] for c in criteria}
    for section in sections:
        if section["level"] == 1:
            found = _criterion_for(section["title"], criteria)
            if found:
                mapping[found].append(section)
            elif criteria:
                add("CRITERION_NOT_COVERED", "warning",
                    f"Criterion mapping unknown for template section '{section['number']} {section['title']}'.",
                    "Check by hand which criterion this section answers.", section["number"])
    coverage = []
    for criterion in criteria:
        mapped = mapping[criterion["id"]]
        covered = any(s["matched"] and s["word_count"] >= min_words for s in mapped)
        coverage.append({"id": criterion["id"], "criterion": criterion["name"], "covered": covered,
                         "sections": [s["number"] for s in mapped]})
        if parseable and not covered:
            add("CRITERION_NOT_COVERED", "action_required" if mapped else "warning",
                f"No non-empty section answers the criterion '{criterion['name']}'." if mapped else
                f"Criterion mapping unknown: no template heading matches '{criterion['name']}'.",
                "Add the section for this criterion.", mapped[0]["number"] if mapped else "")

    subsections = [(s, _words(" ".join([s["title"], *s["guidance"]]))) for s in template["sections"]
                   if s["level"] > 1]
    state = {s["number"]: s for s in sections}
    flagged: set[str] = set()
    for criterion in criteria:
        numbers = {n for c in coverage if c["id"] == criterion["id"] for n in c["sections"]}
        for aspect in criterion.get("aspects", []):
            wanted = _words(aspect)
            scored = [(len(wanted & words), s) for s, words in subsections
                      if s["number"].split(".")[0] in numbers]
            overlap, best = max(scored, key=lambda x: x[0], default=(0, None))
            if overlap < 3 or best["optional"] or best["number"] in flagged:
                continue
            found = state.get(best["number"])
            if found and (not found["matched"] or found["word_count"] < min_words):
                flagged.add(best["number"])
                add("ASPECT_SECTION_MISSING", "warning",
                    f"'{best['number']} {best['title']}' is missing or empty; it answers: {aspect[:140]}",
                    "Cover this aspect in that section.", best["number"])

    counts = {s: sum(i["severity"] == s for i in issues) for s in ("action_required", "warning")}
    status = "action_required" if counts["action_required"] else ("warning" if counts["warning"] else "passed")
    return {"status": status, "counts": counts, "sections": sections, "criteria": coverage, "issues": issues,
            "settings": {"min_words": min_words, "fuzzy_ratio": FUZZY, "page_limit": page_limit,
                         "page_limit_source": page_limit_source}, "disclaimer": DISCLAIMER}
