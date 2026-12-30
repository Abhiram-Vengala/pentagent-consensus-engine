"""Check every quoted rule against the official Work Programme, on the page the rules file names.

    python -m api.programmes.check EIC-2027-Work-Programme.pdf
    python -m api.programmes.check EIC-Work-Programme-2026.pdf 2026     (2025 likewise)

Also accepts a plain-text copy whose pages start with their printed page number on a line of its own.
Exit status 0 only when every quote is found.
"""
from __future__ import annotations

import hashlib
import io
import re
import sys
from pathlib import Path

from . import registry


def _plain(text: str) -> str:
    """Spacing, line breaks and dash or quote styles differ between readers; the words may not."""
    text = text.translate(dict.fromkeys(map(ord, "‐‑‒–—−"), "-"))
    text = text.translate({ord("’"): "'", ord("‘"): "'", ord("“"): '"', ord("”"): '"'})
    return re.sub(r"\s+", "", text).lower()


def text_pages(text: str) -> dict[int, str]:
    lines = text.split("\n")
    numbers = [(i, int(m.group(1))) for i, line in enumerate(lines)
               if (m := re.fullmatch(r"\s*(\d{1,3})\s*", line))]
    if not numbers:
        return {}
    best, previous = [1] * len(numbers), [None] * len(numbers)
    for j, (at, value) in enumerate(numbers):
        for k in range(j - 1, -1, -1):
            before, lower = numbers[k]
            if at - before > 260:
                break
            if 1 <= value - lower <= 2 and best[k] + 1 > best[j]:
                best[j], previous[j] = best[k] + 1, k
    j = max(range(len(numbers)), key=lambda i: best[i])
    chain = []
    while j is not None:
        chain.append(numbers[j])
        j = previous[j]
    chain.reverse()
    ends = [start for start, _ in chain[1:]] + [len(lines)]
    return {value: "\n".join(lines[start:end]) for (start, value), end in zip(chain, ends)}


def pdf_pages(data: bytes) -> dict[int, str]:
    from pypdf import PdfReader
    return {n: page.extract_text() or "" for n, page in enumerate(PdfReader(io.BytesIO(data)).pages, 1)}


def check(pages: dict[int, str], data: dict) -> list[dict]:
    wanted = [(name, r["page"], r["quote"]) for name, r in data["rules"].items()]
    for c in data["criteria"]:
        wanted.append((c["id"], c["page"], c["quote"]))
        wanted += [(f"{c['id']} aspect {i}", c["page"], a) for i, a in enumerate(c["aspects"], 1)]
    found = []
    for name, page, quote in wanted:
        here = _plain(pages.get(page, ""))
        # the next page without its own page number, so a passage may run over the break
        following = _plain(re.sub(r"\A\s*\d{1,3}[ \t\r]*\n", "", pages.get(page + 1, "")))
        near, start = here + following, _plain(quote)[:20]
        # a criterion's later questions may begin on the page after its heading
        ok = _plain(quote) in near and (start in here or (" aspect " in name and start in following))
        found.append({"rule": name, "page": page, "found": ok})
    return found


def main(argv: list[str]) -> int:
    if len(argv) not in (1, 2) or (len(argv) == 2 and argv[1] not in [str(d["wp_year"]) for d in registry.all_rules()]):
        print(__doc__)
        return 2
    data = Path(argv[0]).read_bytes()
    pages = pdf_pages(data) if data[:5] == b"%PDF-" else text_pages(data.decode("utf-8"))
    year = argv[1] if len(argv) == 2 else "2027"
    results = check(pages, next(d for d in registry.all_rules() if str(d["wp_year"]) == year))
    for row in results:
        print(f"{'ok     ' if row['found'] else 'MISSING'} p.{row['page']:<4} {row['rule']}")
    print(f"file sha256: {hashlib.sha256(data).hexdigest()}")
    bad = sum(not row["found"] for row in results)
    print("All rules found." if not bad else f"{bad} rule(s) NOT found. Review the rules file before use.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
