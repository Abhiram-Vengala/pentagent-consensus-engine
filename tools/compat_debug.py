"""Show how CASI reads a draft and a template, and why it matched what it matched.

    python tools/compat_debug.py DRAFT TEMPLATE

TEMPLATE is a .docx or .pdf file, for example the stored copy under data/sources/. Text only, each line
cut to 100 characters. It prints headings, captions and decisions, never body text.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.compat.check import check  # noqa: E402
from api.compat.template import structure  # noqa: E402
from api.documents.extract import extract  # noqa: E402

WIDTH = 100


def read(path: Path) -> dict:
    data = path.read_bytes()
    kind = "pdf" if data[:4] == b"%PDF" else "docx" if data[:2] == b"PK" else "txt"
    return extract(data, kind)


def line(text: str) -> str:
    return text if len(text) <= WIDTH else text[:WIDTH - 3] + "..."


def report(draft: dict, template_doc: dict) -> str:
    built = structure(template_doc)
    result = check(built, draft, [], is_pdf=bool(draft["stats"]["pages"]), page_limit=built["page_limit"],
                   page_limit_source="template")
    out = [f"DRAFT stats: {draft['stats']}", "", "== (a) headings in the draft"]
    for b in draft["blocks"]:
        if b["type"] == "heading":
            font = f"size={b.get('size')} bold={b.get('bold')}" if b.get("size") else "no font facts"
            out.append(line(f"p{b['page']} L{b['level']} {b['number'] or '-'} [{font}] "
                            f"{b.get('reason', 'numbered line')}: {b['text']}"))
    out += ["", "== (b) numbered or notable lines NOT treated as headings"]
    for b in draft["blocks"]:
        if b["type"] != "heading" and b.get("rejected"):
            out.append(line(f"p{b['page']} {b['rejected']}: {b['text'][:60]}"))
    for b in draft.get("removed", []):
        out.append(line(f"p{b['page']} {b['reason']}: {b['text'][:60]}"))
    out += ["", "== (c) template sections and tables"]
    for s in built["sections"]:
        out.append(line(f"{s['number']} {s['title']} -> {s.get('requirement', 'optional' if s['optional'] else 'mandatory')}"))
        if s.get("source_quote"):
            out.append(line(f"      quote: {s['source_quote']}"))
    for t in built["tables"]:
        out.append(line(f"Table {t['number']} -> {t.get('requirement', 'optional' if t['optional'] else 'mandatory')}"))
        if t.get("source_quote"):
            out.append(line(f"      quote: {t['source_quote']}"))
    out += ["", "== (d) matching decisions"]
    for s in result["sections"]:
        why = f"{s['match_type']} confidence={s.get('confidence', '-')} p{s['draft_page']} '{s['draft_title']}'" \
            if s["matched"] else "no match"
        out.append(line(f"{s['number']} {s['title']}: {why}"))
    out += ["", f"== result: {result['status']} {result['counts']}"]
    out += [line(f"{i['severity']} {i['code']}: {i['message']}") for i in result["issues"]]
    return "\n".join(out) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(report(read(Path(argv[0])), read(Path(argv[1]))), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
