"""STEP 2 onward: what the reviewers found, merged across reviewers and tied to a criterion and a place.

Only saved text is used. Wording is never rewritten: an item shows one reviewer's own words (the first, in
reviewer order) and says how many reviewers said something similar. A quoted passage is shown as a location
only if it is really in the stored draft; otherwise the item says "location not found".
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Callable

from .corpus import Corpus, Location, quotes_in, tidy

SIMILAR = 0.72
STOP = set("the and for with that this from have has are was were will would could should their there which "
           "about into more than also been being such these those other not but all any can may per its our "
           "your you they them what when where while within without across over under between each".split())


def tokens(text: str) -> set[str]:
    return {w[:6] for w in re.findall(r"[a-z0-9]+", str(text).lower()) if w not in STOP and (len(w) >= 4 or w.isdigit())}


def similarity(a: str, b: str) -> float:
    left, right = tidy(a).lower(), tidy(b).lower()
    if not left or not right:
        return 0.0
    ta, tb = tokens(a), tokens(b)
    jaccard = len(ta & tb) / len(ta | tb) if ta and tb else 0.0
    score = max(SequenceMatcher(None, left, right, autojunk=False).ratio(), jaccard)
    # texts that differ only in their numbers are different findings ("Weakness 1" / "Weakness 2")
    if set(re.findall(r"\d+", left)) != set(re.findall(r"\d+", right)):
        score = min(score, 0.5)
    return score


def cluster(pairs: list[tuple[str, str]]) -> list[dict]:
    """[(reviewer label, text)] -> [{"text", "members", "who"}]. A reviewer counts once per cluster."""
    clusters: list[dict] = []
    for who, text in pairs:
        text = tidy(text)
        if not text:
            continue
        for found in clusters:
            if similarity(found["text"], text) >= SIMILAR:
                if who not in found["who"]:
                    found["who"].append(who)
                if text not in found["members"]:
                    found["members"].append(text)
                break
        else:
            clusters.append({"text": text, "members": [text], "who": [who]})
    return clusters


def action_for(text: str, located: bool) -> str:
    low = tidy(text).lower()
    if re.search(r"\b(remove|delete|redundan\w*|repetit\w*|duplicat\w*)\b", low):
        action = "Remove"
    elif re.search(r"\b(inconsisten\w*|contradict\w*|mismatch\w*|errors?|typos?|incorrect\w*)\b", low):
        action = "Fix"
    elif re.search(r"\b(lacks?|lacking|missing|absent|insufficient\w*|omit\w*|without|limited|"
                   r"no (?:clear|explicit|evidence|detail|description|quantif\w*|metric\w*|plan|baseline|mention)"
                   r"|not (?:defined|specified|provided|quantified|described|justified|demonstrated|addressed|"
                   r"detailed|evidenced|substantiated|included|explained)"
                   r"|does not (?:include|provide|describe|specify|explain|address|demonstrate))", low):
        action = "Add"
    else:
        action = "Clarify"
    return "Replace" if located and action in ("Clarify", "Fix") else action


def _short(text: str, words: int = 8) -> str:
    parts = tidy(text).split()
    return " ".join(parts[:words]) + (" \u2026" if len(parts) > words else "")


def _title(action: str, text: str, where: Location | None) -> str:
    if action == "Replace" and where:
        return f"Replace the paragraph beginning \u201c{_short(where.paragraph, 6)}\u201d"
    return {"Add": "Add missing content: ", "Clarify": "Clarify: ", "Fix": "Fix: ",
            "Remove": "Remove or shorten: "}.get(action, "") + _short(text)


def _instruction(action: str, text: str, where: Location | None, subject: str) -> str:
    finding = f"{subject}: \u201c{text}\u201d"
    place = f" Look at the paragraph beginning \u201c{where.paragraph_start}\u201d." if where else ""
    if action == "Replace":
        return (f"Replace the existing paragraph beginning:\n\u201c{where.paragraph_start}\u201d\n"
                f"with a rewritten paragraph that answers this finding. {finding} "
                "[Write the replacement paragraph from your own project's facts]")
    if action == "Add":
        return (f"Add what is missing. {finding}{place} "
                "[Add: what the reviewers say is missing, written from your own project's facts]")
    if action == "Remove":
        return f"Remove or shorten what the reviewers criticise. {finding}{place}"
    if action == "Fix":
        return f"Fix this point. {finding}{place}"
    return f"Make this clearer in your text. {finding}{place}"


def _words_of(criterion: dict) -> set[str]:
    return tokens(" ".join([criterion["name"], *criterion.get("aspects", [])]))


def assign(text: str, criteria: list[dict], corpus: Corpus, section_criterion: Callable[[str], str | None]
           ) -> tuple[str | None, Location | None, bool]:
    """(criterion id or None, verified location or None, a quote was given but not found)."""
    given = quotes_in(text)
    for quote in given:
        found = corpus.find(quote)
        if found:
            return section_criterion(found.section_id), found, False
    if given:
        unverified = True
    else:
        unverified = False
    mine = tokens(text)
    scored = sorted(((len(mine & _words_of(c)), c["id"]) for c in criteria), reverse=True)
    if scored and scored[0][0] >= 2 and (len(scored) == 1 or scored[0][0] > scored[1][0]):
        return scored[0][1], None, unverified
    return None, None, unverified


def _priority(count: int, total: int, below: bool, split: bool) -> str:
    if below or (total > 1 and count == total):
        return "high"
    if count >= 2 or split:
        return "medium"
    return "low"


def _raw(kind: str, fingerprint: str, action: str, title: str, instruction: str, *, finding: str,
         criterion: dict | None, where: Location | None, raised_by: dict | None, priority: str,
         minority: bool = False, members: list[str] | None = None, unverified: bool = False,
         needs_review: bool = False) -> dict:
    return {"fingerprint": fingerprint, "kind": kind, "code": kind.upper(), "action": action, "title": title,
            "instruction": instruction + (" Location not found." if unverified and not where else ""),
            "priority": priority, "finding": finding, "location": where, "needs_review": needs_review,
            "why": "", "criterion": criterion, "raised_by": raised_by, "minority": minority,
            "members": members or [finding], "unverified_quote": unverified and not where}


def build(result: dict, corpus: Corpus, labels: dict[str, str], criteria: list[dict],
          section_criterion: Callable[[str], str | None]) -> list[dict]:
    """criteria: [{id, name, aspects, threshold, median, scores, median_meets}]."""
    evaluators = sorted(result.get("evaluators") or [], key=lambda e: labels[e["id"]])
    total = len(evaluators)
    by_id = {c["id"]: c for c in criteria}
    chair = (result.get("consensus") or {}).get("chair")
    if isinstance(chair, dict) and isinstance(chair.get("output"), dict):
        chair = chair["output"]
    chair = chair if isinstance(chair, dict) else {}
    items: list[dict] = []

    def crit(cid):
        return {"id": cid, "name": by_id[cid]["name"]} if cid in by_id else None

    def who(names: list[str]) -> dict:
        return {"count": len(names), "total": total, "labels": sorted(names)}

    # -- criteria below their pass mark: the reviewers' own justification --
    for c in criteria:
        low = [e for e in evaluators if c.get("threshold") is not None
               and isinstance((c["scores"] or {}).get(e["id"]), (int, float))
               and c["scores"][e["id"]] < c["threshold"]]
        if not low:
            continue
        pairs, cited = [], {}
        for e in low:
            mine = next((x for x in e.get("criteria") or [] if x.get("axis_id") == c["id"]), {})
            if tidy(mine.get("justification")):
                pairs.append((labels[e["id"]], mine["justification"]))
            for ev in mine.get("evidence") or []:
                found = corpus.find(ev.get("quote", "")) if ev.get("quote") else None
                if found:
                    cited.setdefault(labels[e["id"]], found)
        for group in cluster(pairs):
            where = next((cited[w] for w in group["who"] if w in cited), None)
            action = "Replace" if where else "Clarify"
            below = c.get("median_meets") is False
            items.append(_raw(
                "justification", f"justification:{c['id']}:{tidy(group['text'])[:80].lower()}", action,
                _title(action, group["text"], where), _instruction(action, group["text"], where,
                                                                 f"Reviewers who scored {c['name']} below the pass mark said"),
                finding=group["text"], criterion=crit(c["id"]), where=where, raised_by=who(group["who"]),
                priority="high" if below else _priority(len(group["who"]), total, False, True),
                minority=total > 1 and len(group["who"]) == 1 and not below, members=group["members"]))

    # -- what the chair recorded, tied to a criterion by its own dimension id --
    for item in chair.get("disagreements") or []:
        if isinstance(item, dict) and item.get("dimension_id") in by_id and tidy(item.get("summary")):
            text = tidy(item["summary"])
            more = f" The Chair rated the evidence as {tidy(item.get('evidence_assessment')).replace('_', ' ')}." \
                if item.get("evidence_assessment") else ""
            items.append(_raw("disagreement", f"disagreement:{item['dimension_id']}:{text[:80].lower()}", "Clarify",
                              f"Clarify: {_short(text)}", f"Reviewers differed on this. Make the point easier to "
                              f"judge in your text: \u201c{text}\u201d{more}", finding=text,
                              criterion=crit(item["dimension_id"]), where=None, raised_by=None, priority="medium"))
    for item in chair.get("minority_views") or []:
        if isinstance(item, dict) and item.get("dimension_id") in by_id and tidy(item.get("position")):
            text = tidy(item["position"])
            items.append(_raw("minority", f"minority:{item['dimension_id']}:{text[:80].lower()}", "Clarify",
                              f"Check a minority view: {_short(text)}",
                              f"One reviewer ({tidy(item.get('evaluator_label')) or 'not found'}) held this view alone: "
                              f"\u201c{text}\u201d The Chair's assessment: \u201c{tidy(item.get('chair_assessment'))}\u201d "
                              "Check whether it also applies to your text.", finding=text,
                              criterion=crit(item["dimension_id"]), where=None, raised_by=who([tidy(item.get("evaluator_label")) or "1 reviewer"]),
                              priority="low", minority=True))
    for item in chair.get("omitted_evidence") or []:
        if isinstance(item, dict) and item.get("dimension_id") in by_id and tidy(item.get("description")):
            text = tidy(item["description"])
            items.append(_raw("omitted", f"omitted:{item['dimension_id']}:{text[:80].lower()}", "Clarify",
                              f"Make evidence easier to find: {_short(text)}",
                              f"The Chair found evidence that a reviewer did not take into account "
                              f"({tidy(item.get('evaluator_label')) or 'not found'}): \u201c{text}\u201d Make it "
                              "easier to find in the relevant section.", finding=text,
                              criterion=crit(item["dimension_id"]), where=None, raised_by=None, priority="medium"))

    # -- the reviewers' own lists: weaknesses and improvements together, assumptions apart --
    pools = [("finding", [(labels[e["id"]], t) for e in evaluators
                          for t in [*(e.get("weaknesses") or []), *([e["improvement"]] if tidy(e.get("improvement")) else [])]]),
             ("assumption", [(labels[e["id"]], t) for e in evaluators for t in e.get("critical_assumptions") or []])]
    for pool, pairs in pools:
        for group in cluster(pairs):
            cid, where, unverified = assign(group["text"], criteria, corpus, section_criterion)
            count = len(group["who"])
            below = bool(cid and by_id[cid].get("median_meets") is False)
            if pool == "assumption":
                action = "Clarify"
                title = f"State and support an assumption: {_short(group['text'])}"
                instruction = (f"The reviewers relied on this assumption: \u201c{group['text']}\u201d State it in your "
                               "text and support it. [Add: the evidence that supports this assumption]")
            else:
                action = action_for(group["text"], bool(where))
                title = _title(action, group["text"], where)
                instruction = _instruction(action, group["text"], where, "Reviewers said")
            items.append(_raw(pool, f"{pool}:{cid}:{tidy(group['text'])[:80].lower()}", action, title, instruction,
                              finding=group["text"], criterion=crit(cid), where=where, raised_by=who(group["who"]),
                              priority=_priority(count, total, below, False),
                              minority=total > 1 and count == 1, members=group["members"], unverified=unverified))

    # -- risks the chair left open --
    for key, word in (("residual_risks", "open risk"), ("unsupported_assumptions", "assumption without support")):
        for text in chair.get(key) or []:
            if not isinstance(text, str) or not tidy(text):
                continue
            text = tidy(text)
            cid, where, unverified = assign(text, criteria, corpus, section_criterion)
            items.append(_raw("risk", f"risk:{cid}:{text[:80].lower()}", "Clarify", f"Address an {word}: {_short(text)}",
                              f"The Chair listed an {word}: \u201c{text}\u201d Say in your text how you deal with it. "
                              "[Add: how your project deals with this, from your own facts]", finding=text,
                              criterion=crit(cid), where=where, raised_by=None, priority="medium",
                              unverified=unverified))
    return items
