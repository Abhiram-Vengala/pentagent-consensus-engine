"""Read the award criteria out of the General Annexes. Pure functions; nothing is assumed.

Every value comes with the sentence it was read from and that sentence's page. "Verbatim" means
equal after collapsing whitespace and leaving out running headers and page counters.
"""
from __future__ import annotations

import re

from ..pdftext import normalise, strip_furniture

CRITERIA = {"excellence": "Excellence", "impact": "Impact",
            "implementation": "Quality and efficiency of the implementation"}
CRITERION_HEAD = {"excellence": r"^excellence\b", "impact": r"^impact\b",
                  "implementation": r"^quality and efficiency"}
ACTION_LABELS = {
    "ria_ia": r"^(research and innovation actions?|innovation actions?|RIA\b|IA\b)",
    "csa": r"^(coordination and support actions?|CSA\b)",
    "cofund": r"^((programme )?co-?fund)",
    "tma": r"^(training and mobility|TMA\b)",
    "ppi_pcp": r"^(pre-commercial|public procurement of innovative|PCP\b|PPI\b)",
    "fpa": r"^(framework partnership|FPA\b)",
}
ACTION_BLOCK = {"RIA": "ria_ia", "IA": "ria_ia", "CSA": "csa", "COFUND": "cofund",
                "PCP": "ppi_pcp", "PPI": "ppi_pcp"}
BULLET = re.compile(r"^\s*(?:[•▪●◦‣➢]\s*|[–o-]\s+)")
ANNEX_END = re.compile(r"^(?:general annex(?:es)?\s+)?(?:annex\s+)?(?:[A-H][.:–-]\s*)?"
                       r"(documents|procedure|legal and financial set-up\b.*)$", re.I)
HEADING = re.compile(r"^(?:general annex(?:es)?\s+)?(?:annex\s+)?(?:[A-H]\s*[.:–-]?\s*)?award criteria\b", re.I)

NUMBER = r"(\d+(?:\.\d+)?)"
PATTERNS = {
    "max_score": [rf"out of (five|\d+)\b", r"scale of 0 to (five|\d+)\b"],
    "criterion_threshold": [rf"threshold for individual criteria will be {NUMBER}"],
    "overall_threshold": [rf"overall threshold,? applying to the sum of the (?:three )?individual scores,? "
                          rf"will be {NUMBER}"],
    "impact_weight_ia": [rf"\bimpact\W{{0,3}} will be given a weight of {NUMBER}"],
    "stage1_threshold": [rf"threshold for both individual criteria will be {NUMBER}"],
    "stage1_overall_note": [r"overall threshold[^.]{0,160}?\b\d(?:\.\d)? or \d\.\d",
                            r"\bexpected to be \d(?:\.\d)? or \d\.\d"],
    "half_marks": [r"half[- ](?:marks?|points?|scores?)"],
}


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def find_section(pages: list[dict]) -> list[tuple[int, str]]:
    """(page, line) pairs of the award-criteria section, found by its heading, not by its letter."""
    lines = strip_furniture(pages)
    best: list[tuple[int, str]] = []
    for i, (_, line) in enumerate(lines):
        if len(line) > 70 or re.search(r"\.{4,}", line) or not HEADING.match(line):
            continue
        end = next((j for j in range(i + 3, len(lines)) if ANNEX_END.match(lines[j][1])), len(lines))
        section = lines[i:end]
        if any("threshold" in ln.lower() for _, ln in section) and len(section) > len(best):
            best = section
    return best


class Text:
    """The section as one normalised string that remembers which page each position is on."""

    def __init__(self, lines: list[tuple[int, str]]):
        parts, self.marks, length = [], [], 0
        for page, line in lines:
            line = normalise(line)
            if not line:
                continue
            self.marks.append((length, page))
            parts.append(line)
            length += len(line) + 1
        self.flat = " ".join(parts)
        keep = [(i, c) for i, c in enumerate(self.flat) if not c.isspace()]
        self.squashed = "".join(c for _, c in keep)
        self.index = [i for i, _ in keep]

    def page(self, position: int) -> int:
        return next((p for start, p in reversed(self.marks) if start <= position), 0)

    def locate(self, fragment: str) -> tuple[str, int] | None:
        """The exact source wording that matches a fragment, ignoring spacing."""
        needle = squash(fragment)
        at = self.squashed.find(needle) if needle else -1
        if at < 0:
            return None
        start, end = self.index[at], self.index[at + len(needle) - 1] + 1
        return self.flat[start:end], self.page(start)

    def sentence(self, start: int, end: int) -> str:
        boundary = re.compile(r"(?<=[.!?:])\s+(?=[A-Z‘'\"•▪])")
        left = 0
        for found in boundary.finditer(self.flat, 0, start):
            left = found.end()
        found = boundary.search(self.flat, end)
        return BULLET.sub("", self.flat[left:found.start() if found else len(self.flat)]).strip()


def find_numbers(text: Text) -> dict:
    """{name: {value, quote, page}} for what is stated; absent names are simply not in the result."""
    out = {}
    for name, patterns in PATTERNS.items():
        for pattern in patterns:
            found = re.search(pattern, text.flat, re.I)
            if not found:
                continue
            value = None
            if found.groups():
                value = 5.0 if found.group(1).lower() == "five" else float(found.group(1))
            out[name] = {"value": value, "quote": text.sentence(found.start(), found.end()),
                         "page": text.page(found.start())}
            break
    return out


def _action_of(line: str) -> str | None:
    if len(line) > 90 or line.rstrip().endswith(".") or BULLET.match(line):
        return None
    for key, pattern in ACTION_LABELS.items():
        if re.match(pattern, line, re.I if len(pattern) > 30 else 0) or \
                (key != "ria_ia" and re.match(pattern, line, re.I)) or \
                (key == "ria_ia" and re.match(r"(?i)^(research and innovation action|innovation action)", line)):
            return key
    return None


def _collect(rows: list[tuple]) -> dict:
    """rows: (page, line, bold, action, criterion) in reading order -> {action: {criterion: [bullets]}}."""
    out: dict = {}
    open_bullet: dict = {}
    for page, line, bold, action, criterion in rows:
        if not action or not criterion:
            continue
        slot = out.setdefault(action, {}).setdefault(criterion, [])
        key = (action, criterion)
        found = BULLET.match(line)
        if found:
            rest = line[found.end():].strip()
            slot.append({"parts": [rest] if rest else [], "page": page, "bold": [bold] if rest else []})
            open_bullet[key] = slot[-1]
            continue
        bullet = open_bullet.get(key)
        if bullet is None or not line.strip():
            continue
        done = bullet["parts"] and bullet["parts"][-1].rstrip().endswith((".", ";"))
        if done and line.strip()[:1].isupper():
            open_bullet[key] = None
            continue
        bullet["parts"].append(line.strip())
        bullet["bold"].append(bold)
    return out


def _linear_rows(lines: list[tuple[int, str]], bold_text: str) -> list[tuple]:
    action = criterion = None
    rows = []
    for page, line in lines:
        label = _action_of(line)
        if label:
            action, criterion = label, None
            continue
        head = next((k for k, p in CRITERION_HEAD.items()
                     if len(line) < 70 and "threshold" not in line.lower() and re.match(p, line, re.I)), None)
        if head:
            criterion = head
            continue
        plain = squash(BULLET.sub("", line))
        rows.append((page, line, bool(plain) and plain in bold_text, action, criterion))
    return rows


def _table_rows(pages: list[dict], wanted: set[int]) -> list[tuple]:
    """Read a three-column table from text positions: a header row gives the column starts."""
    rows: list[tuple] = []
    columns: list[float] = []
    action = None
    for page in pages:
        if page["page"] not in wanted or not page.get("spans"):
            continue
        grouped: list[list] = []
        for span in sorted(page["spans"], key=lambda s: (-s[1], s[0])):
            if grouped and abs(grouped[-1][0][1] - span[1]) <= 2.5:
                grouped[-1].append(span)
            else:
                grouped.append([span])
        cells: dict[str, list] = {k: [] for k in CRITERIA}

        def flush():
            for criterion, content in cells.items():
                rows.extend((page["page"], line, bold, action, criterion) for line, bold in content)
                content.clear()

        for group in grouped:
            group.sort(key=lambda s: s[0])
            heads = {}
            for span in group:
                for key, pattern in CRITERION_HEAD.items():
                    if re.match(pattern, span[3].strip(), re.I):
                        heads.setdefault(key, span[0])
            if len(heads) == 3 and heads["excellence"] < heads["impact"] < heads["implementation"]:
                flush()
                columns = [heads["excellence"], heads["impact"], heads["implementation"]]
                continue
            if not columns:
                continue
            label = _action_of(" ".join(s[3].strip() for s in group if s[0] < columns[1] - 8))
            if label:
                flush()
                action = label
                continue
            for i, key in enumerate(CRITERIA):
                low = columns[i] - 10
                high = columns[i + 1] - 10 if i < 2 else 10_000
                part = [s for s in group if low <= s[0] < high]
                if part:
                    line = " ".join(s[3].strip() for s in part)
                    chars = sum(len(s[3]) for s in part if s[3].strip())
                    bold = sum(len(s[3]) for s in part if s[2]) > chars / 2
                    cells[key].append((line, bold))
        flush()
    return rows


def find_aspects(pages: list[dict], section: list[tuple[int, str]], block: str) -> dict:
    """{criterion: [{text, page, bold}]} for one action-type block, or {} when it cannot be read safely."""
    text = Text(section)
    wanted = {page for page, _ in section}
    bold_text = squash("".join(s[3] for p in pages if p["page"] in wanted
                               for s in p.get("spans", []) if s[2]))
    for rows in (_table_rows(pages, wanted), _linear_rows(section, bold_text)):
        found = _collect(rows).get(block, {})
        result: dict = {}
        for criterion in CRITERIA:
            items = []
            for bullet in found.get(criterion, []):
                located = text.locate(" ".join(bullet["parts"])) if bullet["parts"] else None
                if located is None:  # a wording that is not in the source is never used
                    items = []
                    break
                items.append({"text": located[0], "page": located[1],
                              "bold": sum(bullet["bold"]) > len(bullet["bold"]) / 2})
            result[criterion] = items
        if all(result.values()):
            return result
    return {}


def block_text(section: list[tuple[int, str]], limit: int = 8000) -> str:
    return "\n".join(line for _, line in section)[:limit]
