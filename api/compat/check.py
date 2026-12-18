"""Deterministic structure check of a draft against the template and the framework's criteria."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from ..documents.layout import table_label
from ..pdftext import normalise
from .match import FUZZY, match, norm, out_of_order, ratio

MIN_WORDS = 30
DISCLAIMER = ("This checks structure against the template and the criteria's sections only. "
              "It says nothing about the quality or likely score of the proposal.")
STOP = set("the and for with of to a an in on as by be is are or that this will which its their from how "
           "what each where including project proposed work quality extent appropriate".split())


def _words(text: str) -> set[str]:
    return {w[:7] for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in STOP}


def _criterion_for(title: str, criteria: list[dict]) -> str | None:
    for criterion in criteria:
        name, text = norm(criterion["name"]), norm(title)
        if text and (name.startswith(text) or text.startswith(name) or ratio(name, text) >= 0.7
                     or (criterion["id"] == "implementation" and "implementation" in text)):
            return criterion["id"]
    return None


def _count_words(sections: list[dict], blocks: list[dict]) -> None:
    """Words from a matched heading to the next matched heading of the same or a higher rank."""
    for section in sections:
        section["word_count"] = 0
        if section["matched"]:
            later = [o["draft_block"] for o in sections if o["matched"] and o["level"] <= section["level"]
                     and o["draft_block"] > section["draft_block"]]
            end = min(later, default=10 ** 9)
            section["word_count"] = sum(len(b["text"].split()) for b in blocks
                                        if section["draft_block"] <= b["index"] < end
                                        and b["type"] not in ("heading", "caption", "footnote")
                                        and (b["index"] > section["draft_block"] or b.get("strength") != "weak"))


def _title_elsewhere(title: str, blocks: list[dict]) -> dict | None:
    """A heading that may be glued into a paragraph: evidence that the section is not really missing."""
    wanted = norm(title)
    for block in blocks:
        text = norm(block["text"][:2000])
        if not wanted:
            return None
        if len(wanted.split()) >= 2 and re.search(rf"\b{re.escape(wanted)}\b", text):
            return block
        if re.match(rf"(?:\d+ )*{re.escape(wanted)}\b", text) and len(text.split()) <= 12:
            return block
    return None


def _caption_title(caption: str) -> str:
    text = re.sub(r"^(?:Table\s*)?\d+(?:\.\d+)*(?:\s?\.?\s?[a-z](?![a-z]))?\s*[:.–-]?", "", caption, flags=re.I)
    return norm(text)


def _draft_tables(blocks: list[dict]) -> tuple[set[str], str]:
    """(table labels found in captions, all draft text normalised)."""
    labels = set()
    for block in blocks:
        text = block["text"]
        if block["type"] == "caption":
            labels.add(block.get("label"))
        elif re.match(r"(?i)^(?:table\s*\d|\d\.\d\s?\.?\s?[a-z]\.\s)", text):
            labels.add(table_label(text))
        elif block["type"] == "table":
            labels.add(table_label(text) if re.match(r"(?i)^table\s*\d", text) else None)
    return labels - {None}, norm(" ".join(b["text"] for b in blocks))


def check(template: dict, draft: dict, criteria: list[dict], *, is_pdf: bool,
          page_limit: int | None, page_limit_source: str, min_words: int = MIN_WORDS,
          manual: dict | None = None) -> dict:
    blocks = draft["blocks"]
    by_index = {b["index"]: b for b in blocks}
    issues: list[dict] = []
    wanted = {s["number"]: s for s in template["sections"]}

    def add(code, status, message, reason, how_to_fix, template_ref="", block=None, requirement=None,
            quote=""):
        entry = None
        if block is not None:
            entry = {"block": block["index"], "page": block["page"],
                     "excerpt": (block.get("raw_line") or block["text"])[:300]}
        section = wanted.get(template_ref)
        excerpt = quote
        if not excerpt and section:
            excerpt = " ".join([f"{section['number']} {section['title']}.", *section["guidance"]])[:600]
            requirement = requirement or section.get("requirement")
        issues.append({"code": code, "status": status, "severity": status,
                       "requirement": requirement or "mandatory", "message": message, "reason": reason,
                       "how_to_fix": how_to_fix, "suggestion": how_to_fix, "template_ref": template_ref,
                       "template_excerpt": excerpt[:600], "evidence": entry, "draft_ref": entry})

    stats = draft["stats"]
    if stats["words"] < 20 or stats["printable_ratio"] < 0.9:
        add("UNREADABLE_CONTENT", "action_required", "The draft has almost no readable text.",
            "Nothing can be checked without text.", "Export the document again with selectable text.")
    parseable = len(template["sections"]) >= 3
    low_confidence = template.get("parse_confidence", 1.0) < 0.5
    if not parseable:
        add("TEMPLATE_UNPARSEABLE", "needs_review",
            "Fewer than three numbered headings could be read from the template.",
            "The required structure is unknown, so it was not checked.",
            "Upload the official Part B template as a .docx file.")

    sections = match(template["sections"], blocks, manual) if parseable else []
    _count_words(sections, blocks)

    for section in sections:
        number = section["number"]
        label = f"{number} {section['title']}"
        block = by_index.get(section["draft_block"])
        requirement = section["requirement"]
        children = [o for o in sections if o["number"].startswith(number + ".") and o["matched"]]
        if not section["matched"]:
            if requirement in ("optional", "informational") or section["not_applicable"]:
                continue
            source = wanted[number]
            elsewhere = _title_elsewhere(section["title"], blocks)
            if requirement == "conditional":
                add("SECTION_MISSING", "needs_review", f"'{label}' was not found; it applies only in some cases.",
                    "The template attaches a condition that cannot be decided from the draft.",
                    "Add the section if the condition applies to you.", number,
                    requirement=requirement, quote=source.get("source_quote", ""))
            elif children:
                add("SECTION_MISSING", "warning", f"The heading '{label}' was not found, but its subsections were.",
                    "The content appears to be there under its subsections.",
                    "Add the heading with the template's number and title.", number)
            elif elsewhere is not None:
                add("SECTION_MISSING", "needs_review", f"'{label}' is not a separate heading, but its words appear.",
                    "The heading may be joined to other text.",
                    "Choose the heading below, or put the title on its own line.", number, elsewhere)
            else:
                add("SECTION_MISSING", "needs_review" if low_confidence else "action_required",
                    f"Template section '{label}' was not found.",
                    "No heading or text with this title was found.",
                    "Add the section with the template's number and title.", number)
            continue
        if section["match_type"] == "number_context":
            add("SECTION_UNCERTAIN", "needs_review", f"'{section['draft_title'][:80]}' was taken to be '{label}'.",
                "Only the number and the position agree; the title is different.",
                "Confirm the heading, or choose another.", number, block)
        elif section["match_type"] in ("fuzzy", "prefix") and norm(section["draft_title"]) != norm(section["title"]):
            add("SECTION_RENAMED", "warning", f"'{label}' appears as '{section['draft_title'][:100]}'.",
                "The wording differs from the template.", "Use the template's title.", number, block)
        if section["word_count"] < min_words and requirement not in ("optional", "informational"):
            sure = requirement == "mandatory" and section["confidence"] >= 0.85
            add("SECTION_EMPTY", "action_required" if sure else "needs_review",
                f"'{label}' has {section['word_count']} words (minimum {min_words}).",
                "The section has too little text under its heading.", "Write the content of this section.",
                number, block)
    for number in sorted(out_of_order(sections)):
        section = next(s for s in sections if s["number"] == number)
        add("SECTION_OUT_OF_ORDER", "warning", f"'{number} {section['title']}' is not in the template's order.",
            "The template's order differs.", "Follow the order of the template.", number,
            by_index[section["draft_block"]])

    matched = {s["draft_block"] for s in sections if s["matched"]}
    if parseable and matched:  # headings before the first matched section belong to no section
        first = min(matched)
        extra = [b for b in blocks if b["type"] == "heading" and b["index"] < first and b.get("number")
                 and b["level"] == 1]
        if extra:
            names = "; ".join(b["text"][:60] for b in extra[:10])
            more = f"; +{len(extra) - 10} more" if len(extra) > 10 else ""
            add("SECTION_EXTRA", "warning", f"Headings outside the template's sections: {names}{more}.",
                "They fit no template section.", "Check that they belong there.", "", extra[0])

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
                        "It matches an instruction of the template.",
                        "Delete the instruction and write your own text.", "", block)
                    break

    labels, all_text = _draft_tables(blocks)
    passed_tables = []
    for table in template["tables"]:
        title = _caption_title(table["title"])
        requirement = table.get("requirement", "optional" if table["optional"] else "mandatory")
        if table["number"] in labels or (len(title) >= 12 and title in all_text):
            passed_tables.append(table["number"])
            continue
        if requirement in ("optional", "informational"):
            continue
        conditional = requirement == "conditional"
        add("TABLE_MISSING", "needs_review" if conditional or low_confidence else "action_required",
            f"Table {table['number']} was not found" + (" (needed only in some cases)." if conditional else "."),
            "Whether it applies depends on facts that cannot be read reliably from the draft." if conditional
            else "No caption with this label or title was found.",
            f"Add the table with its caption: {table['title'][:120]}" if not conditional
            else "Check the condition; add the table if it applies to you.",
            requirement=requirement, quote=table.get("source_quote") or table["title"])

    if page_limit:
        if not is_pdf:
            add("PAGE_LIMIT_UNVERIFIED", "needs_review",
                f"The limit is {page_limit} pages ({page_limit_source}); a .docx page count cannot be computed.",
                "Word files have no fixed pages.", "Check the page count yourself, or upload a PDF.")
        elif stats["pages"] > page_limit:
            add("PAGE_LIMIT_EXCEEDED", "action_required",
                f"The PDF has {stats['pages']} pages; the limit is {page_limit} ({page_limit_source}).",
                "Pages over the limit are not evaluated.", "Shorten the proposal.")
    else:
        add("PAGE_LIMIT_UNVERIFIED", "needs_review", "No page limit was found in the template or the annexes.",
            "The limit is unknown.", "Check the call's page limit yourself.")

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
                    "No award criterion has a matching name.",
                    "Check by hand which criterion this section answers.", section["number"])
    coverage = []
    for criterion in criteria:
        mapped = mapping[criterion["id"]]
        numbers = [s["number"] for s in mapped]
        inside = [s for s in sections if any(s["number"] == n or s["number"].startswith(n + ".") for n in numbers)]
        covered = any(s["matched"] and s["word_count"] >= min_words for s in inside)
        coverage.append({"id": criterion["id"], "criterion": criterion["name"], "covered": covered,
                         "sections": numbers})
        if parseable and not covered:
            status = "warning"
            if mapped:  # only as certain as the findings about its sections
                serious = any(i["status"] == "action_required" and any(
                    i["template_ref"] == n or i["template_ref"].startswith(n + ".") for n in numbers)
                    for i in issues)
                status = "action_required" if serious else "needs_review"
            add("CRITERION_NOT_COVERED", status,
                f"No non-empty section answers the criterion '{criterion['name']}'." if mapped else
                f"Criterion mapping unknown: no template heading matches '{criterion['name']}'.",
                "Evaluators score this criterion.", "Add the section for this criterion.",
                numbers[0] if numbers else "")

    subsections = [(s, _words(" ".join([s["title"], *s["guidance"]]))) for s in template["sections"]
                   if s["level"] > 1]
    state = {s["number"]: s for s in sections}
    flagged: set[str] = set()
    for criterion in criteria:
        numbers = {n for c in coverage if c["id"] == criterion["id"] for n in c["sections"]}
        for aspect in criterion.get("aspects", []):
            aspect_words = _words(aspect)
            scored = [(len(aspect_words & words), s) for s, words in subsections
                      if s["number"].split(".")[0] in numbers]
            overlap, best = max(scored, key=lambda x: x[0], default=(0, None))
            if overlap < 3 or best["optional"] or best["number"] in flagged:
                continue
            found = state.get(best["number"])
            if found and (not found["matched"] or found["word_count"] < min_words):
                flagged.add(best["number"])
                add("ASPECT_SECTION_MISSING", "warning",
                    f"'{best['number']} {best['title']}' is missing or empty; it answers: {aspect[:140]}",
                    "An aspect of a criterion may be uncovered.", "Cover this aspect in that section.",
                    best["number"])

    flagged_refs = {i["template_ref"] for i in issues}
    passed = [f"Section {s['number']} {s['title']}" for s in sections
              if s["matched"] and s["number"] not in flagged_refs]
    passed += [f"Table {n}" for n in passed_tables]
    counts = {s: sum(i["status"] == s for i in issues) for s in ("action_required", "needs_review", "warning")}
    status = next((s for s in ("action_required", "needs_review", "warning") if counts[s]), "passed")
    counts["passed"] = len(passed)
    return {"status": status, "counts": counts, "sections": sections, "criteria": coverage, "issues": issues,
            "passed": passed, "template_tables": [t["number"] for t in template["tables"]],
            "settings": {"min_words": min_words, "fuzzy_ratio": FUZZY, "page_limit": page_limit,
                         "page_limit_source": page_limit_source}, "disclaimer": DISCLAIMER}
