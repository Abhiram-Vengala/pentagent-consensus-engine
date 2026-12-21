"""STEP 1 of the plan: structure and drafting content, from the compatibility check and the stored text.

Everything here is read from the stored check or proved from the draft text itself. Nothing is guessed:
a replacement is offered only where two spellings of the same term both occur in the draft.
"""
from __future__ import annotations

import re
from collections import Counter

from .corpus import Corpus, Location, tidy

STATUS_PRIORITY = {"action_required": "high", "needs_review": "medium", "warning": "low"}
ORDER = ("INSTRUCTIONS_LEFT", "PLACEHOLDER", "UNREADABLE_CONTENT", "TEMPLATE_UNPARSEABLE", "SECTION_MISSING",
         "SECTION_EMPTY", "TABLE_MISSING", "CRITERION_NOT_COVERED", "ASPECT_SECTION_MISSING", "SECTION_RENAMED",
         "SECTION_UNCERTAIN", "SECTION_OUT_OF_ORDER", "SECTION_EXTRA", "PAGE_LIMIT_EXCEEDED",
         "PAGE_LIMIT_UNVERIFIED", "TERMINOLOGY")
MAX_PLACEHOLDERS = 25
_PLACEHOLDER = re.compile(
    r"\[\s*(?:TODO|TBD|TBC|XXX|FIXME|insert\b[^\]]{0,80}|add\b[^\]]{0,80}|to be (?:completed|defined|added)[^\]]{0,60})\]"
    r"|\b(?:TODO|TBD|TBC|FIXME|XXX)\b"
    r"|(?i:\binsert (?:text |content )?here\b|\blorem ipsum\b|\bclick here to enter text\b|\bto be completed\b"
    r"|\b(?:your|enter) text here\b)")


def _item(fingerprint: str, code: str, action: str, title: str, instruction: str, *, priority: str,
          finding: str = "", location: Location | None = None, needs_review: bool = False,
          why: str = "", extra: dict | None = None) -> dict:
    return {"fingerprint": fingerprint, "kind": "structure", "code": code, "action": action, "title": title,
            "instruction": instruction, "priority": priority, "finding": finding, "location": location,
            "needs_review": needs_review, "why": why, "criterion": None, "raised_by": None, "minority": False,
            "members": [], **(extra or {})}


def _quote(text: str, limit: int = 300) -> str:
    cut = tidy(text)
    return cut if len(cut) <= limit else cut[:limit].rsplit(" ", 1)[0] + " \u2026"


def from_compat(report: dict | None, corpus: Corpus) -> list[dict]:
    """One item per issue of the stored compatibility check."""
    if not report:
        return []
    titles = {s["number"]: s for s in report.get("sections") or [] if isinstance(s, dict)}
    items: list[dict] = []
    for issue in report.get("issues") or []:
        code, ref = issue.get("code", ""), issue.get("template_ref") or ""
        status = issue.get("status", "warning")
        priority = STATUS_PRIORITY.get(status, "low")
        unsure = status == "needs_review"
        section = titles.get(ref, {})
        name = f"{ref} {section.get('title', '')}".strip()
        message, how = tidy(issue.get("message")), tidy(issue.get("how_to_fix"))
        excerpt = tidy(issue.get("template_excerpt"))
        fp = f"{code}:{ref}"
        if code == "SECTION_MISSING":
            ask = f" The template asks for: \u201c{_quote(excerpt)}\u201d" if excerpt else ""
            items.append(_item(
                fp, code, "Add", f"Add the missing section {name}",
                f"Add a section headed \u201c{name}\u201d, using the template's number and title.{ask} "
                f"[Add: the content of section {name}, written from your own project]"
                + (" The check was not sure this section is missing, so look for it first." if unsure else ""),
                priority=priority, finding=message, needs_review=unsure, why=tidy(issue.get("reason"))))
        elif code == "SECTION_EMPTY":
            items.append(_item(fp, code, "Add", f"Write the content of section {name}",
                               f"{message} [Add: the content of section {name}, written from your own project]",
                               priority=priority, finding=message, needs_review=unsure))
        elif code == "SECTION_RENAMED":
            draft = tidy(section.get("draft_title"))
            items.append(_item(fp, code, "Fix", f"Rename the heading of section {ref}",
                               f"Change the heading \u201c{draft}\u201d to \u201c{name}\u201d, the template's wording."
                               if draft else f"{message} {how}", priority=priority, finding=message))
        elif code == "SECTION_UNCERTAIN":
            items.append(_item(fp, code, "Clarify", f"Confirm the heading for section {name}",
                               f"{message} {how}", priority=priority, finding=message, needs_review=True))
        elif code == "SECTION_OUT_OF_ORDER":
            items.append(_item(fp, code, "Fix", f"Move section {name}",
                               f"Move section \u201c{name}\u201d to follow the template's order.",
                               priority=priority, finding=message))
        elif code == "SECTION_EXTRA":
            items.append(_item(fp, code, "Fix", "Check headings outside the template's sections",
                               f"{message} {how}", priority=priority, finding=message, needs_review=True))
        elif code == "INSTRUCTIONS_LEFT":
            evidence = issue.get("evidence") or {}
            found = corpus.find(evidence.get("excerpt", "")[:300]) if evidence.get("excerpt") else None
            where = f"The paragraph beginning \u201c{found.paragraph_start}\u201d" if found else "A paragraph"
            items.append(_item(
                f"{code}:{tidy(found.paragraph)[:60] if found else tidy(evidence.get('excerpt'))[:60]}", code,
                "Remove", "Remove template guidance text",
                f"{where} is the template's own guidance. Delete it, then write your own text for that section."
                + ("" if found else " Location not found."), priority="high", finding=message, location=found))
        elif code == "TABLE_MISSING":
            caption = tidy(excerpt) or message
            items.append(_item(fp + tidy(message)[:40], code, "Add", f"Add the missing table ({tidy(message)[:60]})",
                               f"{message} [Add: the table with its caption, filled from your own project: "
                               f"{_quote(caption, 160)}]", priority=priority, finding=message, needs_review=unsure))
        elif code in ("PAGE_LIMIT_EXCEEDED", "PAGE_LIMIT_UNVERIFIED"):
            exceeded = code == "PAGE_LIMIT_EXCEEDED"
            items.append(_item(fp, code, "Fix" if exceeded else "Clarify",
                               "Shorten the proposal to the page limit" if exceeded else "Check the page limit yourself",
                               f"{message} {how}", priority=priority, finding=message, needs_review=unsure))
        elif code in ("CRITERION_NOT_COVERED", "ASPECT_SECTION_MISSING"):
            items.append(_item(fp + tidy(message)[:40], code, "Add", "Cover a criterion or aspect that has no text",
                               f"{message} [Add: the content that covers it, written from your own project]",
                               priority=priority, finding=message, needs_review=unsure))
        else:
            items.append(_item(fp + tidy(message)[:40], code or "OTHER", "Fix", message[:80] or "Fix a structure problem",
                               f"{message} {how}".strip(), priority=priority, finding=message, needs_review=unsure))
    return items


def placeholders(corpus: Corpus) -> list[dict]:
    """Left-over template or drafting markers such as [TODO], TBD or 'insert here'."""
    items: list[dict] = []
    hidden = 0
    for section, index, line in corpus.all_lines():
        found = [m.group(0) for m in _PLACEHOLDER.finditer(line)]
        if not found:
            continue
        if len(items) >= MAX_PLACEHOLDERS:
            hidden += 1
            continue
        where = corpus.locate_line(section["id"], index)
        marks = ", ".join(dict.fromkeys(f"\u201c{tidy(f)}\u201d" for f in found))
        items.append(_item(
            f"PLACEHOLDER:{tidy(line)[:60]}", "PLACEHOLDER", "Remove", "Replace or delete a drafting placeholder",
            f"The paragraph beginning \u201c{where.paragraph_start}\u201d still contains {marks}. Delete the marker "
            "and write the real text. [Add: the missing text, written from your own project]",
            priority="high", finding=f"Placeholder text left in the draft: {marks}.", location=where))
    if hidden:
        items.append(_item("PLACEHOLDER:more", "PLACEHOLDER", "Remove", "More drafting placeholders were found",
                           f"{hidden} more paragraphs contain drafting placeholders and are not listed here. "
                           "Search your draft for TODO, TBD, TBC and \u201cinsert here\u201d. Location not found.",
                           priority="high", finding=f"{hidden} more placeholders."))
    return items


def terminology(corpus: Corpus) -> list[dict]:
    """Two spellings of one term in the same draft, e.g. Human-AI and HumanAI. Proved, never guessed."""
    text = corpus.text()
    hyphenated = Counter(m.group(0) for m in re.finditer(r"\b[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+\b", text))
    words = Counter(m.group(0) for m in re.finditer(r"\b[A-Za-z][A-Za-z0-9]*\b", text))
    seen: set[str] = set()
    replacements: list[dict] = []
    undecided: list[str] = []
    for form in sorted(hyphenated):
        parts = form.split("-")
        key = "".join(parts).lower()
        if key in seen or len(key) < 6:
            continue
        seen.add(key)
        forms: dict[str, Counter] = {"hyphen": Counter(), "joined": Counter(), "spaced": Counter()}
        for found, count in hyphenated.items():
            if "".join(found.split("-")).lower() == key and found.count("-") == len(parts) - 1:
                forms["hyphen"][found] += count
        for found, count in words.items():
            if found.lower() == key:
                forms["joined"][found] += count
        spaced = re.compile(r"\b" + r"\s+".join(re.escape(p) for p in parts) + r"\b", re.I)
        for match in spaced.finditer(text):
            forms["spaced"][tidy(match.group(0))] += 1
        present = {k: v for k, v in forms.items() if v}
        if len(present) < 2 or not forms["hyphen"]:
            continue
        totals = {k: sum(v.values()) for k, v in present.items()}
        best = max(totals.values())
        winners = [k for k, v in totals.items() if v == best]
        if len(winners) != 1:
            undecided.append(" / ".join(v.most_common(1)[0][0] for v in present.values()))
            continue
        target = present[winners[0]].most_common(1)[0][0]
        for kind, counter in present.items():
            if kind == winners[0]:
                continue
            for surface, count in counter.items():
                replacements.append({"from": surface, "to": target, "from_count": count, "to_count": best})
    items: list[dict] = []
    if replacements:
        lines = " ".join(f"* {r['from']} \u2192 {r['to']}" for r in replacements)
        items.append(_item(
            "TERMINOLOGY:" + "|".join(sorted(f"{r['from']}>{r['to']}" for r in replacements)), "TERMINOLOGY", "Fix",
            "Correct terminology globally",
            "Both spellings occur in your draft. Apply these replacements throughout:",
            priority="low", finding="The same term is spelled two ways: " + "; ".join(
                f"{r['from']} ({r['from_count']}x) and {r['to']} ({r['to_count']}x)" for r in replacements),
            extra={"replacements": replacements, "replacement_lines": lines}))
    if undecided:
        items.append(_item(
            "TERMINOLOGY:choose:" + "|".join(sorted(undecided)), "TERMINOLOGY", "Clarify",
            "Choose one spelling for a term used two ways",
            "These terms are spelled two ways about equally often, so CASI cannot say which is intended: "
            + "; ".join(undecided) + ". Pick one and use it everywhere.",
            priority="low", needs_review=True, finding="Terms spelled two ways: " + "; ".join(undecided)))
    return items


def build(report: dict | None, corpus: Corpus) -> list[dict]:
    items = from_compat(report, corpus) + placeholders(corpus) + terminology(corpus)
    key = {code: n for n, code in enumerate(ORDER)}
    seen: set[str] = set()
    unique = []
    for item in items:
        if item["fingerprint"] in seen:
            continue
        seen.add(item["fingerprint"])
        unique.append(item)
    unique.sort(key=lambda i: key.get(i["code"], len(ORDER)))
    return unique
