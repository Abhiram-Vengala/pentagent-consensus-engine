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
from datetime import datetime, timezone

from . import registry

PROTOCOL_ID = "eic-pathfinder-open-2027-stage1-v1.0"
EVALUATORS = 5
EPSILON = 1e-9
RECOMMENDATIONS = ["Meets both criterion thresholds", "Fails one criterion threshold",
                   "Fails both criterion thresholds"]


def is_eic_protocol(protocol_id: str | None) -> bool:
    return str(protocol_id or "").startswith("eic-")


# ---- framework --------------------------------------------------------------------------------------


def framework(extracted_at: str) -> tuple[str, dict, dict]:
    """(storage key, engine protocol, record) built only from the reviewed rules file."""
    data = registry.rules()
    sha = registry.rules_sha256(data)
    source = {"sha256": data["source"]["checked_copy_sha256"], "title": data["source"]["title"],
              "url": data["source"]["url"], "retrieved_at": data["source"]["checked_on"], "origin": "rules_file"}

    def ref(rule: str, page: int, quote: str) -> str:
        return json.dumps({"rule": rule, "document": source["title"], "page": page, "quote": quote,
                           "sha256": source["sha256"]}, ensure_ascii=False)

    shared = [ref(name, value["page"], value["quote"]) for name, value in data["rules"].items()
              if name in ("averaging", "scale")]
    dimensions = [{"id": c["id"], "group": "Award criteria", "name": c["name"],
                   "question": f"How well does the proposal address the {c['name']} criterion?",
                   "threshold": c["threshold"], "weight": c["weight"], "aspects": c["aspects"],
                   "source_refs": [ref(c["id"], c["page"], c["quote"]), *shared]} for c in data["criteria"]]
    criteria = [{"id": c["id"], "name": c["name"], "threshold": c["threshold"], "weight": c["weight"],
                 "aspects": c["aspects"], "aspect_pages": [c["page"]] * len(c["aspects"]),
                 "rules": [c["quote"]]} for c in data["criteria"]]
    record = {"eic": True, "action_type": "", "stage": data["stage"], "period": str(data["wp_year"]),
              "criteria": criteria, "numbers": {}, "scale": data["scale"],
              "overall_threshold": data["overall_threshold"], "source": source, "section_excerpt": "",
              "extracted_at": extracted_at,
              "checks": {"warnings": ["Rules transcribed from the official work programme and checked by code "
                                      "against a text copy of it; not yet reviewed by a person.",
                                      data["template"]]}}
    protocol = {
        "protocol_id": PROTOCOL_ID, "protocol_version": data["rules_version"],
        "domain": "Horizon Europe, EIC Pathfinder Open 2027, first stage (short proposal)",
        "evaluation_objective": "Assessment of a short proposal against the two Stage 1 award criteria",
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
        "prompts": {"master": "master_eic_pathfinder_v1.0.md", "wrapper": "eic_pathfinder_v1.0.md",
                    "chair": "chair_v1.0.md"},
        "recommendations": RECOMMENDATIONS, "dimensions": dimensions,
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


def layout(extracted: dict) -> dict:
    """Where Excellence and Impact are, and how many pages they take. Unknown stays unknown."""
    blocks = extracted["blocks"]
    impact = _find(blocks, "impact")
    excellence = _find(blocks, "excellence", before=impact) if impact is not None else _find(blocks, "excellence")
    total = (extracted.get("stats") or {}).get("pages")
    out = {"excellence": excellence, "impact": impact, "total_pages": total, "limit": registry.rules()["page_limit"],
           "section_pages": None, "cut_after_page": None}
    if excellence is None or impact is None or impact <= excellence or not blocks[excellence].get("page"):
        return out
    implementation = _find(blocks, "implementation", after=impact)
    start = blocks[excellence]["page"]
    end = total
    if implementation is not None and blocks[implementation].get("page"):
        previous = blocks[implementation - 1].get("page") or blocks[implementation]["page"]
        end = previous
    if not end:
        return out
    out["section_pages"] = end - start + 1
    if out["section_pages"] > out["limit"]:
        out["cut_after_page"] = start + out["limit"] - 1
    return out


def build_sections(extracted: dict) -> tuple[list[dict], dict]:
    """(sections for the Information Package, layout). Pages over the limit are left out, as evaluators
    would not see them."""
    found = layout(extracted)
    cut = found["cut_after_page"]
    titles = {"X-1": "Text before the first recognised section", "1": "Excellence", "2": "Impact",
              "3": "Implementation (not part of the Stage 1 criteria)"}
    texts: dict[str, list[str]] = {key: [] for key in titles}
    current = "X-1"
    implementation = _find(extracted["blocks"], "implementation", after=found["impact"]) \
        if found["impact"] is not None else None
    for position, block in enumerate(extracted["blocks"]):
        if cut is not None and (block.get("page") or 0) > cut:
            continue
        if position == found["excellence"]:
            current = "1"
            continue
        if position == found["impact"]:
            current = "2"
            continue
        if position == implementation:
            current = "3"
            continue
        texts[current].append(_line(block))
    return [{"id": key, "title": titles[key], "text": "\n".join(texts[key]).strip()}
            for key in titles if "\n".join(texts[key]).strip()], found


def package_data(proposal_id: str, title: str, draft: dict, framework_id: str, sections: list[dict]) -> dict:
    return {"package_id": f"{proposal_id}-d{draft['version_no']}", "title": title,
            "subject": "EIC Pathfinder Open 2027, first stage short proposal, Part B sections 1 and 2",
            "sections": sections,
            "metadata": {"topic_id": registry.rules()["topic_id"], "draft_sha256": draft["sha256"],
                         "framework_id": framework_id}}


# ---- eligibility and completeness -------------------------------------------------------------------


def eligibility(organisations: int | None, letters: int, found: dict, now: datetime | None = None) -> dict:
    """Code checks only. Counting documents never establishes that a proposal is eligible."""
    data = registry.rules()
    minimum, limit = data["minimum_organisations"], data["page_limit"]
    now = now or datetime.now(timezone.utc)
    deadline = datetime.fromisoformat(data["deadline_utc"].replace("Z", "+00:00"))
    missing = None if organisations is None else max(organisations - letters, 0)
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
    if now > deadline:
        issues.append(("deadline_passed", "The deadline for this call has passed."))
    if found.get("cut_after_page") is not None:
        issues.append(("over_page_limit", f"Over the {limit}-page limit: the extra pages were not assessed."))
    elif found.get("section_pages") is None:
        total = found.get("total_pages")
        size = f" (your file has {total} pages)" if total else ""
        issues.append(("page_limit_not_checked",
                       f"We couldn't find both section headings, so check the {limit}-page limit yourself{size}."))
    return {"line": issues[0][1] if issues else
            "Eligibility was only partly checked: letters were counted, not read.",
            "problem": bool(issues), "issues": [code for code, _ in issues],
            "organisations": organisations, "letters": letters, "letters_missing": missing,
            "section_pages": found.get("section_pages"), "page_limit": limit,
            "checked_at": now.replace(microsecond=0).isoformat()}


# ---- the reported result ----------------------------------------------------------------------------


def _mean(values: list[float]) -> float:
    return math.fsum(values) / len(values)


def report(protocol: dict, evaluations: dict[str, dict], consensus: dict, checks: dict | None) -> dict:
    """``evaluations`` is the final evaluation of each of the five evaluators, keyed by id.

    Official method (Work Programme p. 31): average each criterion over the evaluators, then take the
    weighted sum. Each threshold applies to its own average, so a strong criterion cannot hide a weak one.
    """
    dimensions = protocol["dimensions"]
    rows = {eid: {d["id"]: (evaluations[eid].get("scores") or {}).get(d["id"]) for d in dimensions}
            for eid in sorted(evaluations)}
    complete = len(rows) == EVALUATORS and all(
        isinstance(v, (int, float)) and not isinstance(v, bool) for row in rows.values() for v in row.values())
    chair = consensus.get("chair") if isinstance(consensus.get("chair"), dict) else {}
    out = {"kind": "eic_pathfinder_open_stage1", "valid": consensus.get("status") == "VALID" and complete,
           "evaluator_scores": [{"evaluator_id": eid, "scores": row} for eid, row in rows.items()],
           "chair": {"role": "deliberation only; it gives no score and does not decide the outcome",
                     "recommendation": (chair.get("output") or chair).get("final_recommendation")},
           "criteria": [], "total": None, "total_max": protocol["scale"]["max"], "meets_thresholds": None,
           "below": [], "outcome": None, "eligibility": checks}
    if not out["valid"]:
        return out
    total = []
    for d in dimensions:
        mean = _mean([rows[eid][d["id"]] for eid in rows])
        meets = mean >= d["threshold"] - EPSILON
        total.append(d["weight"] * mean)
        out["criteria"].append({"axis_id": d["id"], "name": d["name"], "score": round(mean, 4),
                                "threshold": d["threshold"], "weight": d["weight"], "meets": meets})
        if not meets:
            out["below"].append(d["name"])
    out["total"] = round(math.fsum(total), 4)
    out["meets_thresholds"] = not out["below"]
    out["outcome"] = RECOMMENDATIONS[min(len(out["below"]), 2)]
    return out
