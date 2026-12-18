"""PDF layout: rebuild lines with their font size, weight and position, then say what each line is.

Uses pypdf's text visitor only. Nothing here knows any template: it marks how strongly a line looks
like a heading; the matching step decides what it means.
"""
from __future__ import annotations

import io
import re
from collections import Counter

from pypdf import PdfReader

from ..pdftext import MAX_PAGES

TAGS = re.compile(r"#[@§$%&].*?[@§$%&]#")
HINT = re.compile(r"\s*(?:\[[^\]]*\]|\((?:OPTIONAL|optional|Optional)\b[^)]*\))")
NUMBERED = re.compile(r"^(?:Section\s+)?(\d{1,2}(?:\.\d{1,2}){0,2})\.?\s+(\S.*)$")
BULLET = re.compile(r"^(?:[•▪●◦➢]|[–o-]\s)\s*")
CAPTION_START = re.compile(r"^(?:(?:Table|Figure|GANTT\s+Chart)\b(?!\s+of\b)|Fig\.|\d\.\d[a-z]\.\s+\S)", re.I)
CAPTION_TABLE = re.compile(r"^(?:Table\s*)?(\d+(?:\.\d+)*(?:\s?\.?\s?[a-z])?)(?![\w])", re.I)
# a table label glued to the end of another line: "... 525.5 3.1b. Description ..."
GLUED = re.compile(r"(?<=[\d.])\s+(?=(?:\d\.\d[a-z]\.\s+[A-Z])|(?:Table\s+\d[\d.]*[a-z]?\s*[:.]\s+[A-Z]))")
CITATION = re.compile(r"et al|doi|https?:|www\.|available|\b(?:19|20)\d\d\b|\b[A-Z][\w'’-]+,\s+[A-Z]\.", re.I)
MARKER = re.compile(r"^(?:\d{1,3}|[*†‡])\s*(?=\S)")
MARGIN = 0.12


def table_label(text: str) -> str | None:
    """'Table 3.1.b', '3.1 b', 'GANTT Chart 3.1a' -> '3.1b'. Figures have no table label."""
    text = re.sub(r"^GANTT\s+Chart\s*", "", text.strip(), flags=re.I)
    found = CAPTION_TABLE.match(text)
    if not found:
        return None
    label = re.sub(r"\s", "", found.group(1).lower())
    return re.sub(r"\.(?=[a-z]$)", "", label)


def _fragments(page):
    found: list[tuple] = []

    def visit(text, cm, tm, font, size):
        if not text or not text.strip("\n"):
            return
        x = cm[0] * tm[4] + cm[2] * tm[5] + cm[4]
        y = cm[1] * tm[4] + cm[3] * tm[5] + cm[5]
        scale = abs(tm[3] or tm[0] or 1) * abs(cm[3] or cm[0] or 1)
        font = font or {}
        name = str(font.get("/BaseFont", "")).lower()
        bold = any(mark in name for mark in ("bold", "black", "heavy"))
        descriptor = font.get("/FontDescriptor")
        if descriptor is not None:
            flags = descriptor.get_object().get("/Flags", 0)
            bold = bold or bool(int(flags) & (1 << 18))
        found.append((x, y, round(size * scale, 1), bold, text.replace("\n", " ")))

    text = page.extract_text(visitor_text=visit) or ""
    return found, text


def _join(parts: list[tuple]) -> dict:
    """One line from its fragments (x, y, size, bold, text), in the order the PDF draws them."""
    text, bold_chars, chars, sizes, lead, leading, columns = "", 0, 0, Counter(), "", True, []
    end = None
    for x, _, size, bold, piece in parts:
        gap = end is not None and x - end > size * 1.2
        if gap and text and not text.endswith(" "):
            text += " "
        if not columns or (end is not None and x - end > size * 2.5):
            columns.append([round(x), ""])
        columns[-1][1] += piece
        text += piece
        end = x + len(piece) * size * 0.5
        n = len(piece.strip())
        chars += n
        sizes[size] += n
        bold_chars += n if bold else 0
        leading = leading and (bold or not piece.strip())
        if leading:
            lead += piece
    size = sizes.most_common(1)[0][0] if sizes else 0.0
    return {"text": " ".join(text.split()), "size": size, "bold": bold_chars > 0.6 * max(chars, 1),
            "lead": " ".join(lead.split()), "x": parts[0][0], "y": parts[0][1],
            "columns": [(x, " ".join(t.split())) for x, t in columns if t.strip()]}


def read_lines(data: bytes) -> tuple[list[dict], int, float]:
    """(lines in reading order, page count, page height)."""
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ValueError("the PDF is password protected")
        if len(reader.pages) > MAX_PAGES:
            raise ValueError(f"the PDF has more than {MAX_PAGES} pages")
        lines, height = [], 842.0
        for number, page in enumerate(reader.pages, start=1):
            height = float(page.mediabox.height) or height
            fragments, plain = _fragments(page)
            if not any(f[4].strip() for f in fragments):
                fragments = [(50.0, height - 60 - 12 * i, 10.0, False, ln)
                             for i, ln in enumerate(plain.splitlines())]
            group: list[tuple] = []
            for fragment in fragments:
                if not fragment[4].strip():
                    if group and abs(fragment[1] - group[0][1]) <= 3:
                        group.append(fragment)
                    continue
                if group and abs(fragment[1] - group[-1][1]) > max(3.0, group[-1][2] * 0.45):
                    lines.append({**_join(group), "page": number})
                    group = []
                group.append(fragment)
            if group:
                lines.append({**_join(group), "page": number})
        return [ln for ln in lines if ln["text"]], len(reader.pages), height
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"the PDF could not be read ({type(exc).__name__})") from exc


def furniture(lines: list[dict], height: float) -> tuple[list[dict], list[dict]]:
    """(kept, removed): running headers and footers, and bare page numbers."""
    def key(line):
        return re.sub(r"\d+", "#", line["text"]), round(line["y"] / 4)

    def in_margin(line):
        return line["y"] < height * MARGIN or line["y"] > height * (1 - MARGIN)

    seen: dict[tuple, set] = {}
    for line in lines:
        if in_margin(line):
            seen.setdefault(key(line), set()).add(line["page"])
    kept, removed = [], []
    for line in lines:
        counter = re.match(r"^(?:Part \S+ - )?(?:Page )?\d{1,3}(?: of \d+)?$", line["text"]) and in_margin(line)
        if counter or len(seen.get(key(line), ())) >= 3:
            reason = "footer" if line["y"] < height / 2 else "header"
            removed.append({"page": line["page"], "reason": reason, "text": line["text"]})
        else:
            kept.append(line)
    return kept, removed


def body_size(lines: list[dict]) -> float:
    sizes: Counter = Counter()
    for line in lines:
        sizes[line["size"]] += len(line["text"])
    return sizes.most_common(1)[0][0] if sizes else 10.0


def _footnote_flags(lines: list[dict], body: float, height: float) -> None:
    inside, page = False, None
    for line in lines:
        if line["page"] != page:
            inside, page = False, line["page"]
        small = line["size"] <= body - 0.5
        if not small:
            inside = False
            continue
        low = line["y"] < height * 0.4
        marker = MARKER.match(line["text"])
        if low and marker and (CITATION.search(line["text"]) or line["size"] <= body * 0.8):
            inside = True
        if inside:
            line["kind"] = "footnote"


def heading_strength(line: dict, body: float) -> tuple[str | None, str | None, str, str]:
    """(strength, number, title, reason). strength is strong, medium, weak or None."""
    text = line["text"]
    plain = HINT.sub("", text).strip()
    found = NUMBERED.match(plain)
    larger = line["size"] > body + 0.5
    smaller = line["size"] < body - 0.5
    if re.search(r"\.{4,}", text) or len(plain) > 150 or smaller:
        return None, None, text, "small print" if smaller else "too long or a contents line"
    if found:
        number, title = found.group(1), NUMBERED.match(text).group(2).strip()
        bare = found.group(2)
        if not (bare[:1].isupper() and len(bare.split()) <= 16 and int(number.split(".")[0]) <= 12):
            return None, None, text, "numbered sentence"
        if re.search(r"[.;,]$", bare) or (bare.endswith(":") and not line["bold"]):
            return None, None, text, "ends like a sentence"
        if larger or line["bold"]:
            return "strong", number, title, "bold or large numbered line"
        if "." in number:
            return "medium", number, title, "dotted number on its own line"
        return "weak", number, title, "numbered list item"
    short = len(plain.split()) <= 12 and plain[:1].isupper() and not re.search(r"[.;:,]$", plain)
    if short and larger and not BULLET.match(plain):
        return "medium", None, text, "larger than body text"
    if short and line["bold"] and not BULLET.match(plain) and len(plain) <= 80 and line["x"] < 120:
        return "medium", None, text, "short bold line"
    return None, None, text, "body text"


def split_run_in(line: dict, body: float) -> tuple[dict, str] | None:
    """'2.1 Pathways: PRESEC is designed ...' -> (heading line, rest)."""
    text = line["text"]
    if not NUMBERED.match(text) or line["size"] < body - 0.5:
        return None
    number_end = NUMBERED.match(text).start(2)
    found = re.search(r":\s+(?=\S)", text[number_end:])
    cut = number_end + found.start() if found else None
    lead = line["lead"]
    bold_lead = len(lead) > number_end and len(lead) < len(text) - 3
    if cut is not None and (cut <= len(lead) + 1 or (cut <= 90 and len(text) - cut > 40)):
        head, rest = text[:cut], text[cut + 1:].strip()
    elif bold_lead and lead.endswith((":", ".")):
        head, rest = lead[:-1], text[len(lead):].strip()
    else:
        return None
    bare = HINT.sub("", head[number_end:]).strip()
    if not bare or not bare[:1].isupper() or len(bare.split()) > 16 or not rest:
        return None
    return {**line, "text": head.strip(), "bold": line["bold"] or len(lead) >= len(head)}, rest


def pdf_blocks(data: bytes) -> tuple[list[dict], dict, list[dict]]:
    """(blocks, extra stats, removed lines)."""
    lines, pages, height = read_lines(data)
    for line in lines:
        line["text"] = " ".join(TAGS.sub("", line["text"]).split())
        line["lead"] = " ".join(TAGS.sub("", line["lead"]).split())
    lines, removed = furniture([ln for ln in lines if ln["text"]], height)
    body = body_size(lines)
    _footnote_flags(lines, body, height)
    split: list[dict] = []
    for line in lines:
        pieces = GLUED.split(line["text"]) if not line.get("kind") else [line["text"]]
        for i, piece in enumerate(pieces):
            split.append({**line, "text": piece, "lead": line["lead"] if i == 0 else "",
                          "bold": line["bold"], "glued": i > 0})

    blocks: list[dict] = []
    buffer: list[dict] = []
    counts = {"run_in_headings": 0, "captions": 0, "footnotes": 0}

    def add(kind, line, text, **extra):
        blocks.append({"type": kind, "text": text, "page": line["page"], "size": line["size"],
                       "bold": line["bold"], **extra})

    def flush():
        if buffer:
            add("paragraph", buffer[0], " ".join(ln["text"] for ln in buffer),
                rejected=buffer[0].get("rejected"))
            buffer.clear()

    def table_rows(start: int) -> int:
        """How many consecutive lines from ``start`` share three or more aligned columns."""
        first, n = split[start]["columns"], 0
        if len(first) < 3:
            return 0
        for line in split[start:]:
            if line["page"] != split[start]["page"] or line.get("kind") or len(line["columns"]) < 3 or \
                    sum(any(abs(x - a) <= 6 for a, _ in first) for x, _ in line["columns"]) < 3:
                break
            n += 1
        return n

    i = 0
    while i < len(split):
        line = split[i]
        text = line["text"]
        if line.get("kind") == "footnote":
            flush()
            add("footnote", line, text, rejected="footnote")
            counts["footnotes"] += 1
            i += 1
            continue
        rows = table_rows(i)
        if rows >= 3 and not CAPTION_START.match(text):
            flush()
            add("table", line, "\n".join(" | ".join(t for _, t in r["columns"]) for r in split[i:i + rows]))
            i += rows
            continue
        previous = split[i - 1] if i else None
        if previous and buffer and (line["page"] != previous["page"]
                                    or previous["y"] - line["y"] > line["size"] * 1.9
                                    or abs(line["size"] - previous["size"]) > 0.7):
            flush()
        run_in = split_run_in(line, body)
        if run_in:
            head, rest = run_in
            strength, number, title, reason = heading_strength(head, body)
            if strength:
                flush()
                add("heading", head, title, number=number, level=number.count(".") + 1,
                    strength="strong" if head["bold"] else "medium", reason=f"run-in heading, {reason}",
                    run_in=True, raw_line=text[:300])
                counts["run_in_headings"] += 1
                buffer.append({**line, "text": rest, "rejected": None})
                if rest.endswith((".", "?", "!")):
                    flush()
                i += 1
                continue
        if CAPTION_START.match(text) and len(text) <= 220 and (
                line["bold"] or line["glued"] or re.match(r"^\S+(\s+Chart)?\s*[\d.]+\s?[a-z]?\s*[:.]", text)
                or re.match(r"^\d\.\d[a-z]\.", text)):
            flush()
            add("caption", line, text, label=table_label(text) if not text.lower().startswith("fig") else None)
            counts["captions"] += 1
            i += 1
            continue
        strength, number, title, reason = heading_strength(line, body)
        # a heading that wraps: "... [e.g. 3 pages, excluding" / "section 2.3]"
        if strength and i + 1 < len(split) and (text.count("[") > text.count("]") or text.count("(") > text.count(")")):
            merged = {**line, "text": f"{text} {split[i + 1]['text']}"}
            strength, number, title, reason = heading_strength(merged, body)
            i += 1
        if strength in ("strong", "medium"):
            flush()
            add("heading", line, title, number=number, level=number.count(".") + 1 if number else 9,
                strength=strength, reason=reason)
        elif strength == "weak":
            flush()
            add("list", line, text, number=None, strength="weak", heading_number=number,
                heading_title=title, rejected=reason)
        elif BULLET.match(text):
            flush()
            add("list", line, text)
        else:
            line["rejected"] = reason if NUMBERED.match(text) else None
            buffer.append(line)
            if text.endswith((".", ":", "?", "!")):
                flush()
        i += 1
    flush()
    stats = {"body_font_size": body, "headers_footers": len(removed), **counts}
    return blocks, stats, removed
