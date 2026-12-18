"""Read topics out of a Horizon Europe work-programme PDF. Pure functions on (page, line) pairs.

This follows the layout of work-programme topic pages: "<TOPIC ID>: <title>", a conditions table,
"Expected Outcome", "Scope". Anything that cannot be found stays empty.
"""
from __future__ import annotations

import re
from datetime import datetime

from ..pdftext import normalise
from .identifiers import match_key
from .model import Opportunity

# Two-stage topics end in a lower-case "-two-stage" (HORIZON-CL4-2027-02-DIGITAL-EMERGING-52-two-stage).
ID = r"(?:HORIZON|ERC)(?:-[A-Z0-9]+){2,}(?:-two-stage)?"
HEADING = re.compile(rf"^(?:\d+\.\s+)?({ID})\s*(?:[:.–]\s*(.*))?$")
LEADER = re.compile(r"\.{4,}|…{2,}")
ACTIONS = [
    ("COFUND", r"co-?fund"), ("PCP", r"pre-commercial procurement|\bPCP\b"),
    ("PPI", r"public procurement of innovative|\bPPI\b"), ("CSA", r"coordination and support action|\bCSA\b"),
    ("RIA", r"research and innovation action|\bRIA\b"), ("IA", r"innovation action|\bIA\b"),
]
STOP = re.compile(r"^(Destination\b|Call - |Call:|Other actions not subject|APPENDIX\b|Budget\d?$)", re.I)


def _candidates(lines: list[tuple[int, str]]) -> list[tuple[int, str, str]]:
    out = []
    for i, (_, line) in enumerate(lines):
        if LEADER.search(line):
            continue  # table of contents
        found = HEADING.match(line)
        if found and (found.group(2) is not None or line.strip() == found.group(1)):
            rest = (found.group(2) or "").strip()
            if not re.match(r"^[\d .,]+$", rest or "x"):  # a budget-table row
                out.append((i, found.group(1), rest))
    return out


def _block(lines, start: int, ident: str) -> list[tuple[int, str]]:
    block = [lines[start]]
    for page, line in lines[start + 1:start + 900]:
        found = HEADING.match(line)
        if (found and match_key(found.group(1)) != match_key(ident)
                and not found.group(1).startswith(ident) and not ident.startswith(found.group(1))):
            break
        if STOP.match(line) and len(block) > 5:
            break
        block.append((page, line))
    return block


def _score(block) -> int:
    text = "\n".join(line for _, line in block).lower()
    return sum(word in text for word in
               ("expected outcome", "scope", "type of action", "conditions", "contribution", "budget"))


def topic_ids(lines: list[tuple[int, str]]) -> list[str]:
    """Topic IDs that have a real topic block (not only a mention in a table)."""
    found: dict[str, str] = {}
    for i, ident, _ in _candidates(lines):
        if match_key(ident) not in found and _score(_block(lines, i, ident)) >= 3:
            found[match_key(ident)] = ident
    return list(found.values())


def _between(text: str, start: str, end: str) -> str:
    found = re.search(start, text, re.I | re.M)
    if not found:
        return ""
    rest = text[found.end():]
    stop = re.search(end, rest, re.I | re.M) if end else None
    return (rest[:stop.start()] if stop else rest).strip(" :\n")


def _date(text: str) -> str:
    for fmt in ("%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(text.replace("Sept ", "Sep "), fmt).date().isoformat()
        except ValueError:
            pass
    return ""


def _action(text: str) -> str:
    where = re.search(r"type of action", text, re.I)
    for window in ([text[where.end():where.end() + 250]] if where else []) + [text[:2500]]:
        flat = normalise(window)
        hits = []
        for code, pattern in ACTIONS:
            found = re.search(pattern, flat, re.I if len(pattern) > 12 else 0)
            if found:
                hits.append((found.start(), code))
        if hits:
            return min(hits)[1]
    return ""


def _call_id(ident: str, whole: str) -> str:
    parts = ident.split("-")
    for n in range(len(parts) - 1, 2, -1):
        prefix = "-".join(parts[:n])
        if re.search(rf"(?<![A-Z0-9-]){re.escape(prefix)}(?![A-Z0-9-])", whole):
            return prefix
    return ""


def _dates(whole: str, block_text: str, call_id: str) -> tuple[str, list[str]]:
    windows = [block_text]
    if call_id:
        windows += [whole[m.start():m.start() + 2500]
                    for m in re.finditer(rf"{re.escape(call_id)}(?![A-Z0-9-])", whole)][:40]
    day = r"(\d{1,2}\s+[A-Z][a-z]{2,8}\.?\s+20\d\d)"
    for window in windows:
        deadline = re.search(rf"Deadline(?:\(s\)|s)?(?: date)?\s*:?\s*{day}", window)
        if not deadline:
            continue
        opening = re.search(rf"Opening(?: date)?\s*:?\s*{day}", window)
        found = [_date(normalise(deadline.group(1)).replace(".", ""))]
        second = re.search(rf"{day}\s*\(Second Stage\)", window)
        if second:
            found.append(_date(normalise(second.group(1)).replace(".", "")))
        return (_date(normalise(opening.group(1)).replace(".", "")) if opening else "",
                sorted({d for d in found if d}))
    return "", []


def _destination(lines, start: int) -> tuple[str, str]:
    for _, line in reversed(lines[:start]):
        if LEADER.search(line):
            continue
        if re.match(r"^(Other actions not subject to calls|APPENDIX\b)", line, re.I):
            return "", f"No destination: the topic sits under '{line.strip()}' in the work programme."
        found = re.match(r"^Destination\s*(?:\d+)?\s*[-–:]\s*(.{4,160})$", line)
        if found:
            return found.group(1).strip(), ""
    return "", "No destination heading was found before this topic."


def parse_topic(lines: list[tuple[int, str]], identifier: str) -> Opportunity | None:
    matches = [(i, ident, rest) for i, ident, rest in _candidates(lines)
               if match_key(ident) == match_key(identifier)]
    scored = [(_score(_block(lines, i, ident)), i, ident, rest) for i, ident, rest in matches]
    if not scored or max(scored)[0] < 3:
        return None
    _, start, ident, rest = max(scored, key=lambda s: (s[0], -s[1]))
    block = _block(lines, start, ident)
    text = "\n".join(line for _, line in block)
    whole = "\n".join(line for _, line in lines)

    title = rest
    for _, line in block[1:6]:
        if re.match(r"^(Call|Specific conditions|General conditions|Conditions|Expected|Type of|"
                    r"Indicative|Admissib|Eligib)", line, re.I):
            break
        title = f"{title} {line}"
    title = normalise(title)[:300]

    call_id = _call_id(identifier if "-" in identifier else ident, whole)
    opening, deadlines = _dates(whole, text, call_id)
    destination, note = _destination(lines, start)
    outcome_at = r"^Expected (EU )?Outcomes?\b"
    budget = re.search(r"(?:total indicative )?budget[^.]{0,120}?EUR\s*([\d.,]+)\s*million", normalise(text), re.I)
    contribution = re.search(r"(?:between EUR\s*[\d.,]+\s*(?:million\s*)?and\s*(?:EUR\s*)?[\d.,]+\s*million|"
                             r"(?:EU )?contribution[^.]{0,80}?EUR\s*[\d.,]+\s*million)", normalise(text), re.I)
    return Opportunity(
        topic_id=ident, title=title, destination=destination, destination_note=note, call_id=call_id,
        action_type=_action(text), opening_date=opening, deadlines=deadlines,
        two_stage=bool(re.search(r"two[- ]stage|\(First Stage\)", text, re.I)),
        lump_sum=bool(re.search(r"lump[- ]sum", text, re.I)),
        budget_total=f"EUR {budget.group(1)} million" if budget else "",
        contribution_range=contribution.group(0) if contribution else "",
        conditions_text=_between(text, r"\A.*\n", outcome_at) if re.search(outcome_at, text, re.I | re.M) else "",
        expected_outcomes_text=_between(text, outcome_at + r"\s*:?", r"^Scope\b"),
        scope_text=_between(text, r"^Scope\b\s*:?", ""),
        topic_text=text,
        source_pages=sorted({page for page, _ in block}),
    )