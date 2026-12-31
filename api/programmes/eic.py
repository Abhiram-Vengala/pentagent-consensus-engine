"""EIC Pathfinder Open Stage 1: the framework, the proposal adapter, eligibility and the reported result.

Three things are kept apart:
* the five evaluators give the only numbers;
* the Chair deliberates and writes; nothing here reads a number or an outcome from it;
* the reported result is arithmetic on the five evaluators' final scores, done in this file.
"""
from __future__ import annotations

import json
import math
import re
import statistics
from datetime import datetime, timezone

from . import prefill, registry

PROTOCOL_ID = "eic-pathfinder-open-2027-stage1-v1.0"  # registry.protocol_id() of the 2027 rules
EVALUATORS = 5
EPSILON = 1e-9
RECOMMENDATIONS = ["Meets both criterion thresholds", "Fails one criterion threshold",
                   "Fails both criterion thresholds"]
FULL_RECOMMENDATIONS = ["Meets all criterion thresholds", "Fails one criterion threshold",
                        "Fails two or more criterion thresholds"]


def recommendations(data: dict) -> list[str]:
    return RECOMMENDATIONS if data["stage"] == "stage1" else FULL_RECOMMENDATIONS


def is_eic_protocol(protocol_id: str | None) -> bool:
    return str(protocol_id or "").startswith("eic-")


# ---- framework --------------------------------------------------------------------------------------


def framework(data: dict, extracted_at: str) -> tuple[str, dict, dict]:
    """(storage key, engine protocol, record) built only from the reviewed rules file."""
    short = data["stage"] == "stage1"
    year = data["wp_year"]
    sha = registry.rules_sha256(data)
    source = {"sha256": data["source"]["checked_copy_sha256"], "title": data["source"]["title"],
              "url": data["source"]["url"], "retrieved_at": data["source"]["checked_on"], "origin": "rules_file"}

    def ref(rule: str, page: int, quote: str) -> str:
        return json.dumps({"rule": rule, "document": source["title"], "page": page, "quote": quote,
                           "sha256": source["sha256"]}, ensure_ascii=False)

    shared = [ref(name, value["page"], value["quote"]) for name, value in data["rules"].items()
              if name in ("averaging", "weighting", "scale")]
    dimensions = [{"id": c["id"], "group": "Award criteria", "name": c["name"],
                   "question": f"How well does the proposal address the {c['name']} criterion?",
                   "threshold": c["threshold"], "weight": c["weight"], "aspects": c["aspects"],
                   "source_refs": [ref(c["id"], c["page"], c["quote"]), *shared]} for c in data["criteria"]]
    criteria = [{"id": c["id"], "name": c["name"], "threshold": c["threshold"], "weight": c["weight"],
                 "aspects": c["aspects"], "aspect_pages": [c["page"]] * len(c["aspects"]),
                 "rules": [c["quote"]]} for c in data["criteria"]]
    notes = ["Rules transcribed from the official work programme and checked by code against a text copy "
             "of it; not yet reviewed by a person.", data["template"]]
    if not short:
        notes.append("Half-point score steps are this tool's own choice; the work programme text for this "
                     "call does not state them.")
    record = {"eic": True, "needs": registry.needs(data), "action_type": "", "stage": data["stage"], "period": str(data["wp_year"]),
              "criteria": criteria, "numbers": {}, "scale": data["scale"],
              "overall_threshold": data["overall_threshold"], "source": source, "section_excerpt": "",
              "extracted_at": extracted_at,
              "checks": {"warnings": notes}}
    protocol = {
        "protocol_id": registry.protocol_id(data), "protocol_version": data["rules_version"],
        "domain": f"Horizon Europe, EIC Pathfinder Open {year}, "
                  + ("first stage (short proposal)" if short else "full proposal"),
        "evaluation_objective": "Assessment of a short proposal against the two Stage 1 award criteria" if short
                                else "Assessment of a full proposal against the three award criteria",
        "axis_noun": "criterion", "scale": data["scale"], "normalised_scale_factor": 10.0,
        "statistics": {"sd_ddof": 1, "cv_consensus_max": 0.10, "cv_high_confidence_max": 0.05,
                       "score_spread_max_fraction_of_span": 0.20},
        "triggers": {"max_review_cycles": 1, "outlier_z": 2.0, "outlier_fraction_of_span": 0.20,
                     "minority_z": 1.5, "minority_pct": 0.20, "recommendation_rank_gap": 2},
        "stage_b_context_reveal": {"pcs_below_normalised": 70, "cv_above": 0.20},
        # The engine's own total is the plain sum (0-10). The figure shown is the weighted one, below.
        "scoring": {"aggregation": "sum", "overall_threshold": None, "per_axis_triggers": True,
                    "axis_range_max_points": 1.5, "axis_outlier_points_from_median": 1.5,
                    "threshold_straddle": True, "icc_min_axes": 6},
        "prompts": {"master": f"master_eic_pathfinder{'' if short else '_full'}_v1.0.md",
                    "wrapper": f"eic_pathfinder{'' if short else '_full'}_v1.0.md", "chair": "chair_v1.0.md"},
        "recommendations": recommendations(data), "dimensions": dimensions,
        "provenance": provenance(record, "transcribed"),
    }
    return f"eic:{data['scheme']}:{data['wp_year']}:{data['stage']}:{sha}", protocol, record


def provenance(record: dict, status: str, **extra: str) -> dict:
    return {"status": status, "basis": f"{record['source']['title']}, award criteria",
            "extracted_at": record["extracted_at"],
            "sources": json.dumps([record["source"]], ensure_ascii=False),
            "checks": json.dumps(record["checks"], ensure_ascii=False), **extra}


# ---- proposal ---------------------------------------------------------------------------------------

_HEADINGS = {"excellence": re.compile(r"^(1\s*[.)]?\s*)?excellence\s*$", re.I),
             "impact": re.compile(r"^(2\s*[.)]?\s*)?impact\s*$", re.I),
             "implementation": re.compile(
                 r"^(3\s*[.)]?\s*)?(quality and efficiency of (the )?implementation|implementation)\s*$", re.I)}


def _line(block: dict) -> str:
    number = block.get("number") if block.get("type") == "heading" else None
    return " ".join(f"{number or ''} {block.get('text', '')}".split())


def _find(blocks: list[dict], name: str, before: int | None = None, after: int = -1) -> int | None:
    """Position of the section heading. A numbered heading wins; the last one wins over a contents page."""
    hits = [i for i, b in enumerate(blocks) if i > after and (before is None or i < before)
            and len(_line(b)) <= 80 and _HEADINGS[name].match(_line(b))]
    numbered = [i for i in hits if _line(blocks[i])[:1].isdigit()]
    return (numbered or hits or [None])[-1]


# Headings that follow sections 1 to 3 of a full proposal and are outside the page limit.
_AFTER = re.compile(r"^(4\s*[.)]?\s*(ethics|security|annex).*|annex(es)?(\s+\w+)?|ethics( self.assessment)?|security)"
                    r"\s*:?$", re.I)


def layout(extracted: dict, data: dict) -> dict:
    """Where the sections are and how many pages the limited ones take. Unknown stays unknown."""
    full = data["stage"] != "stage1"
    blocks = extracted["blocks"]
    impact = _find(blocks, "impact")
    excellence = _find(blocks, "excellence", before=impact) if impact is not None else _find(blocks, "excellence")
    implementation = _find(blocks, "implementation", after=impact) if impact is not None else None
    after = None
    if full and implementation is not None:
        after = next((i for i in range(implementation + 1, len(blocks))
                      if blocks[i].get("type") == "heading" and _AFTER.match(_line(blocks[i]))), None)
    total = (extracted.get("stats") or {}).get("pages")
    out = {"excellence": excellence, "impact": impact, "implementation": implementation, "after": after,
           "total_pages": total, "limit": data["page_limit"], "section_pages": None, "cut_after_page": None}
    if excellence is None or impact is None or impact <= excellence or not blocks[excellence].get("page") \
            or (full and implementation is None):
        return out
    start = blocks[excellence]["page"]
    # the limited part ends before the first thing that is not part of it
    stop = after if full else implementation
    end = total
    if stop is not None and blocks[stop].get("page"):
        end = blocks[stop - 1].get("page") or blocks[stop]["page"]
    if end and end == total:  # a receipt or seal page at the end of a Portal PDF is not part of the proposal
        last = blocks[implementation if implementation is not None else impact].get("page") or start
        written: dict[int, str] = {}
        for block in blocks:
            if block.get("page"):
                written[block["page"]] = written.get(block["page"], "") + " " + _line(block)
        while end > last and (end not in written or prefill.is_receipt(written[end])):
            end -= 1
        out["last_page"] = end
    if not end:
        return out
    out["section_pages"] = end - start + 1
    if out["section_pages"] > out["limit"]:
        out["cut_after_page"] = start + out["limit"] - 1
    return out


def _first_page(blocks: list[dict], found: dict) -> int:
    """Where the text for the evaluators starts. A Portal PDF begins with administrative forms (names,
    addresses, budget): they are not part of Part B and are never sent to a model."""
    if found["excellence"] is not None:
        return blocks[found["excellence"]].get("page") or 0
    admin = [b.get("page") or 0 for b in blocks if prefill.is_admin(_line(b))]
    return max(admin) + 1 if admin else 0


def build_sections(extracted: dict, data: dict) -> tuple[list[dict], dict]:
    """(sections for the Information Package, layout). Pages over the limit are left out, as evaluators
    would not see them."""
    found = layout(extracted, data)
    cut = found["cut_after_page"]
    full = data["stage"] != "stage1"
    titles = {"X-1": "Text before the first recognised section", "1": "Excellence", "2": "Impact",
              "3": "Quality and efficiency of the implementation" if full
                   else "Implementation (not part of the Stage 1 criteria)",
              "A-1": "Material after sections 1 to 3"}
    starts = {found[name]: key for name, key in (("excellence", "1"), ("impact", "2"), ("implementation", "3"),
                                                 ("after", "A-1")) if found[name] is not None}
    texts: dict[str, list[str]] = {key: [] for key in titles}
    current = "X-1"
    first = _first_page(extracted["blocks"], found)
    last = found.get("last_page")
    for position, block in enumerate(extracted["blocks"]):
        page = block.get("page") or 0
        if (cut is not None and page > cut) or (page and page < first) or (last and page > last):
            continue
        if position in starts:
            current = starts[position]
            if current != "A-1":
                continue
        texts[current].append(prefill.without_emails(_line(block)))
    return [{"id": key, "title": titles[key], "text": "\n".join(texts[key]).strip()}
            for key in titles if "\n".join(texts[key]).strip()], found


def package_data(data: dict, proposal_id: str, title: str, draft: dict, framework_id: str,
                 sections: list[dict]) -> dict:
    kind = "first stage short proposal, Part B sections 1 and 2" if data["stage"] == "stage1" \
        else "full proposal, Part B sections 1 to 3"
    return {"package_id": f"{proposal_id}-d{draft['version_no']}", "title": title,
            "subject": f"EIC Pathfinder Open {data['wp_year']}, {kind}",
            "sections": sections,
            "metadata": {"topic_id": data["topic_id"], "draft_sha256": draft["sha256"],
                         "framework_id": framework_id}}


# ---- eligibility and completeness -------------------------------------------------------------------


def eligibility(data: dict, organisations: int | None, letters: int, found: dict,
                budget_table: bool = False, now: datetime | None = None) -> dict:
    """Code checks only. Counting documents never establishes that a proposal is eligible."""
    minimum, limit, need = data["minimum_organisations"], data["page_limit"], registry.needs(data)
    full = data["stage"] != "stage1"
    now = now or datetime.now(timezone.utc)
    deadline = datetime.fromisoformat(data["deadline_utc"].replace("Z", "+00:00"))
    missing = max(organisations - letters, 0) if need["letters"] and organisations is not None else None
    issues = []  # most important first
    if organisations is None:
        issues.append(("organisations_unknown", "Eligibility not checked: the number of organisations is missing."))
    elif organisations < minimum:
        issues.append(("too_few_organisations",
                       f"Not eligible as it stands: a consortium needs at least {minimum} organisations."))
    if missing:
        verb = "is" if missing == 1 else "are"
        issues.append(("letters_missing", f"Not eligible as it stands: {missing} of {organisations} "
                                          f"letters of commitment {verb} missing."))
    if need["budget_table"] and not budget_table:
        issues.append(("budget_table_missing", "Incomplete as it stands: the detailed budget table is missing."))
    pages = []
    if found.get("cut_after_page") is not None:
        pages.append(("over_page_limit", f"Over the {limit}-page limit: the extra pages were not assessed."))
    elif found.get("section_pages") is None:
        total = found.get("total_pages")
        size = f" (your file has {total} pages)" if total else ""
        headings = "all three section headings" if full else "both section headings"
        pages.append(("page_limit_not_checked",
                      f"We couldn't find {headings}, so check the {limit}-page limit yourself{size}."))
    closed = []
    if now > deadline:
        closed.append(("deadline_passed", "The deadline for this call has passed, so treat this as practice."
                       if full else "The deadline for this call has passed."))
    # for a past call the page problem is the more useful line; for an open one the date is
    issues += pages + closed if full else closed + pages
    unchecked = "organisation countries were not checked" if not need["letters"] else \
        "letters were counted, not read"
    # Only what changes what was assessed. Other mandatory conditions are assumed to be met, as the
    # upload screen says.
    serious = {"over_page_limit"}
    return {"notice": next((text for code, text in issues if code in serious), None),  # all the screen shows
            "line": issues[0][1] if issues else f"Eligibility was only partly checked: {unchecked}.",
            "problem": bool(issues), "issues": [code for code, _ in issues],
            "organisations": organisations, "letters": letters, "letters_missing": missing,
            "budget_table": budget_table, "section_pages": found.get("section_pages"), "page_limit": limit,
            "checked_at": now.replace(microsecond=0).isoformat()}


# ---- the reported result ----------------------------------------------------------------------------


def _mean(values: list[float]) -> float:
    return math.fsum(values) / len(values)


def report(protocol: dict, evaluations: dict[str, dict], consensus: dict, checks: dict | None) -> dict:
    """``evaluations`` is the final evaluation of each of the five evaluators, keyed by id.

    The method is the one in that year's Work Programme: the average (2026, 2027) or the median (2025) of
    each criterion over the evaluators, then the weighted sum. Each threshold applies to its own figure, so
    a strong criterion cannot hide a weak one.
    """
    data = registry.rules_for_protocol(protocol["protocol_id"])
    measure = "median" if data.get("aggregation") == "median" else "average"
    combine = statistics.median if measure == "median" else _mean
    dimensions = protocol["dimensions"]
    rows = {eid: {d["id"]: (evaluations[eid].get("scores") or {}).get(d["id"]) for d in dimensions}
            for eid in sorted(evaluations)}
    complete = len(rows) == EVALUATORS and all(
        isinstance(v, (int, float)) and not isinstance(v, bool) for row in rows.values() for v in row.values())
    chair = consensus.get("chair") if isinstance(consensus.get("chair"), dict) else {}
    out = {"kind": "eic_pathfinder_open_stage1" if data["stage"] == "stage1" else "eic_pathfinder_open",
           "measure": measure, "valid": consensus.get("status") == "VALID" and complete,
           "evaluator_scores": [{"evaluator_id": eid, "scores": row} for eid, row in rows.items()],
           "chair": {"role": "deliberation only; it gives no score and does not decide the outcome",
                     "recommendation": (chair.get("output") or chair).get("final_recommendation")},
           "criteria": [], "total": None, "total_max": protocol["scale"]["max"], "meets_thresholds": None,
           "below": [], "outcome": None, "eligibility": checks}
    if not out["valid"]:
        return out
    total = []
    for d in dimensions:
        mean = combine([rows[eid][d["id"]] for eid in rows])
        meets = mean >= d["threshold"] - EPSILON
        total.append(d["weight"] * mean)
        out["criteria"].append({"axis_id": d["id"], "name": d["name"], "score": round(mean, 4),
                                "threshold": d["threshold"], "weight": d["weight"], "meets": meets})
        if not meets:
            out["below"].append(d["name"])
    out["total"] = round(math.fsum(total), 4)
    out["meets_thresholds"] = not out["below"]
    out["outcome"] = recommendations(data)[min(len(out["below"]), 2)]
    return out
