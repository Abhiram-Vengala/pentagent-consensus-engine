"""Build the revision plan for one finished run from what is already stored. No model is called."""
from __future__ import annotations

import hashlib
import json
from difflib import SequenceMatcher
from pathlib import Path

from .. import db, engine
from ..errors import ApiError
from . import findings, structure
from .corpus import Corpus, tidy

TITLE = "PENTAGENT: Final Sequential Revision Instructions"
NOTICE = "Indicative, not an official evaluation result."
STEP_ONE = "FIX STRUCTURE AND REMOVE DRAFTING CONTENT"
GENERAL = "POINTS FOR THE WHOLE PROPOSAL"
PRIORITY = {"high": 0, "medium": 1, "low": 2}


def labels_of(result: dict) -> dict[str, str]:
    ids = [e["id"] for e in result.get("evaluators") or []]
    mapped = {eid: label for label, eid in (result.get("label_map") or {}).items()
              if isinstance(label, str) and eid in ids}
    for number, eid in enumerate(sorted(ids), start=1):
        mapped.setdefault(eid, f"Evaluator {number}")
    return mapped


def assemble(service, run_id: str) -> dict:
    """Everything the builder reads. Raises ApiError 404 (no such run) or 409 (not a finished, valid run)."""
    run = service.run_row(run_id)
    if run["status"] != "VALID":
        message = ("This evaluation is still running. Improvement steps are available once it has finished."
                   if run["status"] in ("QUEUED", "RUNNING") else
                   "This evaluation has no valid result, so there is nothing to improve from. "
                   "Open the run to see why.")
        raise ApiError(409, "improve_not_available", message)
    result = service.run_result(run_id)
    with service.connect() as con:
        version = db.row(con, "SELECT * FROM proposal_versions WHERE id=?", (run["version_id"],))
        link = db.row(con, "SELECT * FROM version_links WHERE version_id=?", (run["version_id"],))
        stored = db.row(con, "SELECT report_json FROM compat_reports WHERE id=?", (link["report_id"],)) if link else None
    protocol = engine._read_inputs_file(Path(run["run_dir"]), "protocol") or {}
    package = json.loads(version["package_json"]) if version else {}
    return {"run": run, "result": result, "protocol": protocol, "sections": package.get("sections") or [],
            "report": json.loads(stored["report_json"]) if stored else None, "version": version}


def _top(number: str) -> str:
    return str(number).split(".")[0]


def _step_map(data: dict):
    """(order, names, criterion_step, section_step): how criteria and sections line up with steps."""
    report, sections = data["report"], data["sections"]
    criteria = data["result"].get("criteria") or []
    if report:
        top = [s for s in report.get("sections") or [] if "." not in str(s["number"])]
        order = [str(s["number"]) for s in top]
        names = {}
        for s in top:
            heading = tidy(s.get("draft_title")) if s.get("matched") else ""
            names[str(s["number"])] = heading or f"{s['number']} {tidy(s['title'])}"
        crit_step = {c["id"]: (c["sections"][0] if c.get("sections") else None) for c in report.get("criteria") or []}
        rev = {n: c for c, v in crit_step.items() for n in ([v] if v else [])}

        def section_step(section_id: str) -> str | None:
            return _top(section_id[2:]) if section_id.startswith("B-") else None
        return order, names, crit_step, section_step, rev
    order = [str(s["id"]) for s in sections]
    names = {str(s["id"]): tidy(s.get("title")) or str(s["id"]) for s in sections}
    crit_step: dict[str, str | None] = {}
    for c in criteria:
        best = max(((SequenceMatcher(None, c["name"].lower(), names[i].lower()).ratio(), i) for i in order),
                   default=(0, None))
        crit_step[c["axis_id"]] = best[1] if best[0] >= 0.6 else None
    rev = {v: k for k, v in crit_step.items() if v}
    return order, names, crit_step, (lambda section_id: section_id if section_id in names else None), rev


def _priority_sort(item: dict):
    raised = item.get("raised_by") or {}
    agreed = bool(raised) and raised["total"] > 1 and raised["count"] == raised["total"]
    group = 2 if item.get("minority") else (0 if agreed else 1)
    return (group, PRIORITY[item["priority"]], -(raised.get("count") or 0))


def _why(item: dict, below: bool) -> str:
    parts = []
    if item.get("criterion"):
        parts.append(f"Criterion: {item['criterion']['name']}" + (" (its median score is below the pass mark)" if below else ""))
    raised = item.get("raised_by")
    if item["kind"] in ("disagreement", "omitted", "risk"):
        parts.append("noted by the Chair")
    elif raised:
        parts.append(f"raised by {raised['count']} of {raised['total']} reviewers")
    if item.get("minority"):
        parts.append("minority view: only one reviewer raised it")
    if item["kind"] == "structure" and not parts:
        parts.append("found by the compatibility check")
    if item.get("needs_review"):
        parts.append("the check was not sure, so look at it yourself")
    return "; ".join(parts)


def _item_id(fingerprint: str, taken: set[str]) -> str:
    base = "it_" + hashlib.sha1(fingerprint.encode("utf-8")).hexdigest()[:10]
    ident, n = base, 1
    while ident in taken:
        n += 1
        ident = f"{base}{n}"
    taken.add(ident)
    return ident


def build_plan(data: dict) -> dict:
    result, protocol = data["result"], data["protocol"]
    corpus = Corpus(data["sections"])
    labels = labels_of(result)
    dims = {d.get("id"): d for d in protocol.get("dimensions") or [] if isinstance(d, dict)}
    thresholds = (result.get("consensus") or {}).get("thresholds")
    thresholds = thresholds if isinstance(thresholds, dict) else {}
    criteria = [{"id": c["axis_id"], "name": tidy(c["name"]),
                 "aspects": [tidy(a) for a in (dims.get(c["axis_id"]) or {}).get("aspects") or []],
                 "threshold": c.get("threshold"), "median": c.get("median"), "scores": c.get("scores") or {},
                 "median_meets": (thresholds.get(c["axis_id"]) or {}).get("median_meets")
                 if isinstance(thresholds.get(c["axis_id"]), dict) else None}
                for c in result.get("criteria") or []]
    by_id = {c["id"]: c for c in criteria}
    order, names, crit_step, section_step, step_crit = _step_map(data)

    def section_criterion(section_id: str) -> str | None:
        return step_crit.get(section_step(section_id) or "")

    raw_structure = structure.build(data["report"], corpus)
    raw_findings = findings.build(result, corpus, labels, criteria, section_criterion)

    grouped: dict[str, list[dict]] = {}
    for item in raw_findings:
        key = None
        if item["location"]:
            key = section_step(item["location"].section_id)
        if key is None and item["criterion"]:
            key = crit_step.get(item["criterion"]["id"])
        if key is not None and key not in names:
            key = None
        grouped.setdefault(key or "general", []).append(item)

    steps = [{"key": "structure", "name": STEP_ONE, "items": raw_structure,
              "empty_message": "The compatibility check found nothing to fix here."
              if data["report"] else "No compatibility check is stored for this run, so only the draft text was searched."}]
    for key in order:
        if key in grouped:
            steps.append({"key": key, "name": names[key], "items": grouped.pop(key)})
    for key in sorted(k for k in grouped if k != "general"):  # a step key outside the template order
        steps.append({"key": key, "name": names.get(key, key), "items": grouped.pop(key)})
    if grouped.get("general"):
        steps.append({"key": "general", "name": GENERAL, "items": grouped["general"]})

    taken: set[str] = set()
    out_steps = []
    for number, step in enumerate(steps, start=1):
        if step["key"] != "structure":
            step["items"].sort(key=_priority_sort)
        items = []
        for index, item in enumerate(step["items"], start=1):
            below = bool(item.get("criterion") and by_id[item["criterion"]["id"]].get("median_meets") is False)
            where = item["location"]
            if where:
                place = {"section": where.label, "paragraph_start": where.paragraph_start, "verified": True, "note": None}
                ref = {"section_id": where.section_id, "line": where.line}
            elif item.get("unverified_quote"):
                place = {"section": None, "paragraph_start": None, "verified": False, "note": "location not found"}
                ref = None
            else:
                place = {"section": step["name"] if step["key"] not in ("structure", "general") else None,
                         "paragraph_start": None, "verified": None, "note": None}
                ref = None
            items.append({
                "id": _item_id(item["fingerprint"], taken), "number": f"{number}.{index}", "step": number,
                "index": index, "action": item["action"], "title": item["title"], "where": place,
                "instruction": item["instruction"], "why": item.get("why") or _why(item, below),
                "priority": item["priority"], "criterion": item["criterion"], "raised_by": item["raised_by"],
                "minority": item["minority"], "needs_review": item["needs_review"], "kind": item["kind"],
                "fingerprint": item["fingerprint"], "finding": item["finding"], "members": item["members"][:5],
                "ref": ref, "change": None,
                **({"replacements": item["replacements"]} if item.get("replacements") else {})})
        out_steps.append({"number": number, "key": step["key"], "name": step["name"], "items": items,
                          "empty_message": step.get("empty_message") if not items else None})
    run = data["run"]
    return {"title": TITLE, "notice": NOTICE, "run_id": run["id"], "profile": run["profile"],
            "proposal_title": result.get("proposal_title"), "version": result.get("version"),
            "framework_status": (result.get("traceability") or {}).get("status"),
            "criteria": [{"id": c["id"], "name": c["name"], "median": c["median"], "threshold": c["threshold"],
                          "below": c["median_meets"] is False} for c in criteria],
            "steps": out_steps, "change": None, "built_at": db.now()}
