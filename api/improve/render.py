"""The plan as plain markdown and as a Word file, in the revision-brief format:

    PENTAGENT: Final Sequential Revision Instructions
    STEP 1: <NAME>
    1.1 <short action title>
    <what to do and where, with the replacement text if wording was suggested>
"""
from __future__ import annotations

import io
import re
import unicodedata
from urllib.parse import quote as url_quote

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
SUGGEST_LABEL = "Suggested wording, check every fact before using it"
CHANGE_WORDS = {"still_open": "still open", "new": "new", "fixed": "fixed", "needs_review": "needs review"}


def clean(value) -> str:
    return _CONTROL.sub("", str(value if value is not None else "")).strip()


def line(value) -> str:
    return " ".join(clean(value).split())


def md(value) -> str:
    """Text inserted into markdown: it can never start a heading or list, or add a tag, link or code."""
    text = clean(value)
    text = text.replace("\\", "\\\\").replace("`", "\\`").replace("<", "&lt;").replace(">", "&gt;")
    # only the bracket forms that make links, images or reference definitions are neutralised
    text = text.replace("](", "\\](").replace("][", "\\]\\[").replace("![", "!\\[")
    text = re.sub(r"(?m)^(\s*)\[", r"\1\\[", text)
    return re.sub(r"(?m)^(\s*)([#>*+\-]|\d+[.)])(\s)", r"\1\\\2\3", text)


def file_safe(text: str, limit: int = 80) -> str:
    kept = "".join(ch for ch in unicodedata.normalize("NFC", clean(text)) if ch.isalpha() or ch.isdigit() or ch in " ._-")
    kept = " ".join(kept.split()).strip(" .")
    return kept[:limit].strip(" .") or "proposal"


def filename(plan: dict, extension: str) -> str:
    version = plan.get("version")
    suffix = f"v{version}" if isinstance(version, int) and not isinstance(version, bool) else "version not found"
    return f"CASI Revision Instructions - {file_safe(plan.get('proposal_title'))} - {suffix}.{extension}"


def content_disposition(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    ascii_name = "".join(ch for ch in ascii_name if ch.isalnum() or ch in " ._-") or "instructions"
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{url_quote(name, safe='')}"


def _item_lines(item: dict) -> list[str]:
    """Plain lines (no markdown) for one item, shared by both formats."""
    out = [f"{item['number']} {line(item['title'])}"]
    where = item.get("where") or {}
    if where.get("paragraph_start"):
        out.append(f"Where: {line(where['section'])}, paragraph beginning \u201c{line(where['paragraph_start'])}\u201d")
    elif where.get("note"):
        out.append(f"Where: {line(where.get('section')) or 'not stated'} ({line(where['note'])})")
    elif where.get("section"):
        out.append(f"Where: {line(where['section'])}")
    out += [clean(part) for part in clean(item["instruction"]).split("\n") if clean(part)]
    for r in item.get("replacements") or []:
        out.append(f"* {line(r['from'])} \u2192 {line(r['to'])}")
    suggestion = item.get("suggestion")
    if suggestion and suggestion.get("text"):
        out.append(f"{SUGGEST_LABEL}" + (" (needs review: " + "; ".join(map(line, suggestion.get("flagged") or [])) + ")"
                                            if suggestion.get("status") == "needs_review" else "")
                   + (" (stand-in from the fake profile)" if suggestion.get("status") == "stand_in" else "") + ":")
        out.append(clean(suggestion["text"]))
    out.append(f"Why: {line(item['why'])}. Priority: {item['priority']}.")
    if item.get("change"):
        out.append(f"Since the last evaluation: {CHANGE_WORDS.get(item['change'], item['change'])}.")
    if item.get("status") in ("done", "skipped"):
        out.append(f"Status: {item['status']}" + (f". Note: {line(item['note'])}" if item.get("note") else ""))
    return out


def to_markdown(plan: dict) -> str:
    out = [plan["title"], "", f"{md(plan.get('proposal_title') or 'not found')}, version {md(plan.get('version') or 'not found')}. {plan['notice']}", ""]
    for step in plan["steps"]:
        out += [f"STEP {step['number']}: {md(step['name'])}", ""]
        if not step["items"]:
            out += [md(step.get("empty_message") or "Nothing to do here."), ""]
        for item in step["items"]:
            lines = _item_lines(item)
            out.append(md(lines[0]))
            out += [(f"* {md(x[2:])}" if x.startswith("* ") and " \u2192 " in x else md(x)) for x in lines[1:]]
            out.append("")
    change = plan.get("change")
    if change:
        out += ["SINCE THE LAST EVALUATION", ""]
        out += [md(f"Version {change['previous_version']} to this one: {change['counts']['fixed']} fixed, "
                   f"{change['counts']['still_open']} still open, {change['counts']['new']} new, "
                   f"{change['counts']['needs_review']} need review.")]
        out += [md(f"{g['number']} {g['title']} ({CHANGE_WORDS[g['label']]})") for g in change["fixed"]]
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def to_docx(plan: dict) -> bytes:
    from docx import Document
    from docx.shared import Pt, RGBColor

    document = Document()
    normal = document.styles["Normal"]
    normal.font.name, normal.font.size = "Arial", Pt(10.5)
    normal.paragraph_format.space_after = Pt(4)
    document.core_properties.title = line(plan["title"])
    document.core_properties.author = "CASI"
    p = document.add_paragraph()
    r = p.add_run(plan["title"])
    r.bold, r.font.size = True, Pt(16)
    document.add_paragraph(f"{line(plan.get('proposal_title') or 'not found')}, version {line(plan.get('version') or 'not found')}. {plan['notice']}")
    for step in plan["steps"]:
        h = document.add_paragraph()
        h.paragraph_format.space_before, h.paragraph_format.keep_with_next = Pt(14), True
        run = h.add_run(f"STEP {step['number']}: {clean(step['name'])}")
        run.bold, run.font.size = True, Pt(12.5)
        if not step["items"]:
            document.add_paragraph(clean(step.get("empty_message") or "Nothing to do here."))
        for item in step["items"]:
            lines = _item_lines(item)
            t = document.add_paragraph()
            t.paragraph_format.space_before, t.paragraph_format.keep_with_next = Pt(8), True
            t.add_run(lines[0]).bold = True
            for text in lines[1:]:
                para = document.add_paragraph()
                if text.startswith("* ") and " \u2192 " in text:
                    para.paragraph_format.left_indent = Pt(14)
                if text.startswith(("Why:", "Where:", "Since the last", "Status:")):
                    run = para.add_run(text)
                    run.font.size, run.font.color.rgb = Pt(9.5), RGBColor(0x55, 0x55, 0x55)
                elif text.startswith(SUGGEST_LABEL):
                    para.add_run(text).italic = True
                else:
                    para.add_run(text)
    change = plan.get("change")
    if change:
        h = document.add_paragraph()
        h.add_run("SINCE THE LAST EVALUATION").bold = True
        document.add_paragraph(
            f"Version {change['previous_version']} to this one: {change['counts']['fixed']} fixed, "
            f"{change['counts']['still_open']} still open, {change['counts']['new']} new, "
            f"{change['counts']['needs_review']} need review.")
        for g in change["fixed"]:
            document.add_paragraph(f"{g['number']} {line(g['title'])} ({CHANGE_WORDS[g['label']]})")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
