"""Assemble a Pentagent protocol from the extracted rules. Deterministic; no model is called."""
from __future__ import annotations

import json
from pathlib import Path

import yaml
from pentagent.protocol import load_protocol

from . import annexes

SEED = Path(__file__).resolve().parents[2] / "protocols" / "horizon-ria-v1.0.yaml"
STAGES = ("full", "stage1")
NUMBER_NAMES = ("max_score", "criterion_threshold", "overall_threshold", "impact_weight_ia")


class FrameworkError(Exception):
    """code: unsupported_action_type | section_not_found | criteria_not_found | scale_not_found"""

    def __init__(self, code: str, message: str, excerpt: str = ""):
        super().__init__(message)
        self.code, self.message, self.excerpt = code, message, excerpt


def seed() -> dict:
    return yaml.safe_load(SEED.read_text(encoding="utf-8"))


def recommendations(overall: float | None, criteria_have_thresholds: bool) -> list[str]:
    """Best to worst. The engine only checks that a label is on this list."""
    out = ["Meets all thresholds", "Fails one criterion threshold"]
    if overall is not None:
        out.append("Meets criterion thresholds but not the overall threshold")
    out.append("Fails two or more criterion thresholds")
    return out


def build(pages: list[dict], source: dict, action_type: str, stage: str, extracted_at: str) -> tuple[dict, dict]:
    """(protocol dict, full record). ``source`` is the rule_sources row of the General Annexes."""
    block = annexes.ACTION_BLOCK.get(action_type)
    if not block:
        raise FrameworkError("unsupported_action_type",
                             f"Action type '{action_type or 'not found'}' is not supported.")
    section = annexes.find_section(pages)
    if not section:
        raise FrameworkError("section_not_found",
                             "No 'Award criteria' section with thresholds was found in the annexes document.")
    text = annexes.Text(section)
    excerpt = annexes.block_text(section)
    missing_criteria = [name for name in annexes.CRITERIA.values() if name.lower()[:18] not in text.flat.lower()]
    if missing_criteria:
        raise FrameworkError("criteria_not_found", f"Not found in the section: {', '.join(missing_criteria)}.",
                             excerpt)
    numbers = annexes.find_numbers(text)
    if "max_score" not in numbers:
        raise FrameworkError("scale_not_found", "The maximum score per criterion was not found.", excerpt)

    def value(name):
        return numbers[name]["value"] if name in numbers else None

    aspects = annexes.find_aspects(pages, section, block)
    warnings: list[str] = []
    if not aspects:
        warnings.append("The assessment aspects could not be read reliably from the document layout. "
                        "Add them on the verification screen; each must be copied word for word.")
    ids = list(annexes.CRITERIA)
    threshold, overall = value("criterion_threshold"), value("overall_threshold")
    required = ["max_score", "criterion_threshold", "overall_threshold"]
    if stage == "stage1":
        ids = ["excellence", "impact"]
        threshold, overall = value("stage1_threshold"), None
        required = ["max_score", "stage1_threshold"]
        warnings.append("First stage: the overall threshold is set per call, so none is applied. "
                        + numbers.get("stage1_overall_note", {}).get("quote", ""))
        if aspects and any(a["bold"] for c in ids for a in aspects[c]):
            aspects = {c: [a for a in aspects[c] if a["bold"]] or aspects[c] for c in ids}
        elif aspects:
            warnings.append("Stage-1 aspects are not machine-detectable (no bold text found), "
                            "so the full aspect list is shown.")
    if action_type == "IA":
        required.append("impact_weight_ia")
    missing = [n for n in required if value(n) is None]
    if missing:
        warnings.append("Not found in the source, left empty: " + ", ".join(missing))

    top = value("max_score")
    ref = {k: source[k] for k in ("sha256",)}

    def refs(*names):
        return [json.dumps({"rule": n, "document": source["title"], "page": numbers[n]["page"],
                            "quote": numbers[n]["quote"], "sha256": ref["sha256"]}, ensure_ascii=False)
                for n in names if n in numbers]

    criteria = []
    for cid in ids:
        name = annexes.CRITERIA[cid]
        weight_name = "impact_weight_ia" if action_type == "IA" and cid == "impact" else None
        criteria.append({
            "id": cid, "name": name, "threshold": threshold,
            "weight": value(weight_name) or 1.0 if weight_name else 1.0,
            "aspects": [a["text"] for a in aspects.get(cid, [])],
            "aspect_pages": [a["page"] for a in aspects.get(cid, [])],
            "rules": ["max_score", "stage1_threshold" if stage == "stage1" else "criterion_threshold"]
                     + ([weight_name] if weight_name else []),
        })

    base = seed()
    protocol_id = f"horizon-{action_type.lower()}-{stage}-{source['period']}-{source['sha256'][:8]}"
    protocol = {
        **{k: base[k] for k in ("statistics", "triggers", "stage_b_context_reveal", "prompts",
                                "axis_noun", "evaluation_objective")},
        "protocol_id": protocol_id,
        "protocol_version": "1.0",
        "domain": f"Horizon Europe Proposal Evaluation ({action_type}, "
                  f"{'first stage' if stage == 'stage1' else 'full application'}, Part B)",
        "scale": {"min": 0, "max": int(top), "step": 0.5},
        "normalised_scale_factor": round(100 / (top * len(criteria)), 6),
        "scoring": {**base["scoring"], "overall_threshold": overall,
                    "threshold_straddle": threshold is not None},
        "recommendations": recommendations(overall, threshold is not None),
        "dimensions": [{
            "id": c["id"], "group": "Award criteria", "name": c["name"],
            "question": f"How well does the proposal address the {c['name']} criterion?",
            "aspects": c["aspects"], "threshold": c["threshold"], "weight": c["weight"],
            "source_refs": refs(*c["rules"]) + ([] if overall is None else refs("overall_threshold")),
        } for c in criteria],
    }

    squashed = annexes.squash(text.flat)
    seed_values = {"criterion threshold": base["dimensions"][0]["threshold"],
                   "overall threshold": base["scoring"]["overall_threshold"], "maximum score": base["scale"]["max"],
                   "aspects per criterion": [len(d["aspects"]) for d in base["dimensions"]]}
    found_values = {"criterion threshold": threshold, "overall threshold": overall, "maximum score": int(top),
                    "aspects per criterion": [len(c["aspects"]) for c in criteria]}
    checks = {
        "criteria_found": True,
        "quotes_verbatim": all(annexes.squash(n["quote"]) in squashed for n in numbers.values()),
        "numbers_missing": missing,
        "aspects_machine_readable": bool(aspects),
        "step": "stated in source" if "half_marks" in numbers else "default_not_found_in_source",
        "seed_differences": [f"{k}: fetched {found_values[k]}, seed {seed_values[k]}"
                             for k in seed_values if found_values[k] != seed_values[k]],
        "warnings": warnings,
        "descriptors": "Scale descriptors are not verified against the official evaluation form.",
    }
    record = {
        "action_type": action_type, "stage": stage, "period": source["period"], "criteria": criteria,
        "numbers": numbers, "overall_threshold": overall, "scale": protocol["scale"], "checks": checks,
        "source": {k: source[k] for k in ("sha256", "title", "url", "retrieved_at", "origin")},
        "section_excerpt": excerpt, "extracted_at": extracted_at,
    }
    protocol["provenance"] = provenance(record, "auto_extracted")
    load_protocol(protocol)  # the engine rejects inconsistent thresholds and weights
    return protocol, record


def provenance(record: dict, status: str, **extra: str) -> dict:
    """The engine allows only text values here, so structured data is stored as JSON text."""
    return {
        "status": status,
        "basis": f"{record['source']['title']}, award criteria",
        "extracted_at": record["extracted_at"],
        "sources": json.dumps([record["source"]], ensure_ascii=False),
        "checks": json.dumps(record["checks"], ensure_ascii=False),
        **extra,
    }


def fallback(extracted_at: str, reason: str) -> tuple[dict, dict]:
    """The hand-written seed protocol, labelled as such. Used only when the user asks for it."""
    protocol = seed()
    source = {"sha256": "", "title": "Hand-written seed protocol (not from official sources)", "url": "",
              "retrieved_at": extracted_at, "origin": "seed"}
    criteria = [{"id": d["id"], "name": d["name"], "threshold": d["threshold"], "weight": d["weight"],
                 "aspects": d["aspects"], "aspect_pages": [], "rules": []} for d in protocol["dimensions"]]
    record = {"action_type": "RIA", "stage": "full", "period": "", "criteria": criteria, "numbers": {},
              "overall_threshold": 10, "scale": protocol["scale"], "source": source, "section_excerpt": "",
              "extracted_at": extracted_at,
              "checks": {"warnings": [f"Fallback default used: {reason}",
                                      "These values were typed by hand and are not checked against this call."]}}
    protocol["protocol_id"] = "horizon-fallback-ria-v1.0"
    protocol["provenance"] = provenance(record, "fallback_default")
    return protocol, record
