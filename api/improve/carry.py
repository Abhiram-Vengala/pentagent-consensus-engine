"""Carry a plan's progress into the plan of a later run, and say what changed.

An old item is called ``fixed`` only if the new run no longer shows its finding AND the two runs can fairly
be compared. In every doubtful case it is ``needs_review``, never ``fixed``.
"""
from __future__ import annotations

from .findings import similarity

SAME = 0.72
NEAR = 0.5
STRUCTURAL = ("structure",)


def _score(old: dict, new: dict) -> float:
    if old["fingerprint"] == new["fingerprint"]:
        return 1.0
    if old["kind"] in STRUCTURAL or new["kind"] in STRUCTURAL or old["kind"] != new["kind"]:
        return 0.0
    if (old.get("criterion") or {}).get("id") != (new.get("criterion") or {}).get("id"):
        return 0.0
    return max((similarity(a, b) for a in old.get("members") or [old["finding"]]
                for b in new.get("members") or [new["finding"]]), default=0.0)


def comparable(old_run: dict, new_run: dict, compared: dict | None) -> tuple[bool, list[str]]:
    """(can the two runs' reviewer findings be compared fairly, notes in plain words)."""
    notes: list[str] = []
    if compared is None:
        return False, ["The scores of the two runs could not be compared (different frameworks, or the framework "
                       "file is not available), so reviewer findings are not marked as fixed."]
    if old_run["profile"] != new_run["profile"]:
        notes.append(f"The runs used different profiles ({old_run['profile']} and {new_run['profile']}).")
    for text in compared.get("warnings") or []:
        if "different models" in text:
            notes.append("The two runs used different models.")
    if "fake" in (old_run["profile"], new_run["profile"]):
        notes.append("Fake scores come from a hash of the text, so reviewer findings cannot show a real fix.")
    return not notes, notes


def carry(old_plan: dict, old_status: dict[str, dict], new_plan: dict, *, fair: bool) -> list[dict]:
    """Mark ``change`` on the new items and return the old items that no longer appear, each labelled.

    old_status: {item id: {"status", "note"}} saved by the user on the old plan.
    """
    old_items = [i for s in old_plan["steps"] for i in s["items"]]
    new_items = [i for s in new_plan["steps"] for i in s["items"]]
    matched_old: set[str] = set()
    near_old: set[str] = set()
    for new in new_items:
        best, best_score = None, 0.0
        for old in old_items:
            score = _score(old, new)
            if score > best_score:
                best, best_score = old, score
        if best is not None and best_score >= SAME:
            matched_old.add(best["id"])
            new["change"] = "still_open"
            saved = old_status.get(best["id"]) or {}
            new["carried"] = {"status": saved.get("status", "open"), "note": saved.get("note")}
            if saved.get("status") == "done":
                new["carried"]["status"] = "open"
                new["reopened"] = True  # the user ticked it, but the new run still shows the finding
        else:
            new["change"] = "new"
    gone = []
    for old in old_items:
        if old["id"] in matched_old:
            continue
        near = any(NEAR <= _score(old, new) < SAME for new in new_items)
        if old["kind"] in STRUCTURAL or old["kind"] in ("placeholder", "terminology"):
            label = "fixed"
        else:
            label = "fixed" if fair and not near else "needs_review"
        gone.append({"id": old["id"], "number": old["number"], "title": old["title"], "finding": old["finding"],
                     "criterion": old.get("criterion"), "label": label,
                     "note": (old_status.get(old["id"]) or {}).get("note")})
    return gone
