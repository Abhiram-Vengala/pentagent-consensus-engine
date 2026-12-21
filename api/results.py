"""Read a run folder (never write to it) and shape it for the API.

The readers accept a few equivalent shapes (list or mapping, id or dimension_id)
so that small naming differences in engine output do not blank a screen.
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any

_AXIS_KEYS = ("dimension_id", "axis_id", "criterion_id", "id", "dimension", "criterion")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def read_events(run_dir: Path) -> list[dict]:
    path = run_dir / "events.jsonl"
    if not path.exists():
        return []
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            item = json.loads(line)
        except ValueError:  # blank, or a line still being written
            continue
        data = item.get("data")
        if data is None:
            data = {k: v for k, v in item.items()
                    if k not in ("type", "ts", "time", "timestamp", "seq", "hash", "prev_hash")}
        events.append({"type": item.get("type"),
                       "ts": item.get("ts") or item.get("time") or item.get("timestamp"),
                       "data": data})
    return events


def progress(events: list[dict]) -> tuple[str | None, int | None]:
    stage, round_no = None, None
    for event in events:
        data = event.get("data") or {}
        if event["type"] == "state":
            stage = data.get("state") or stage
        if event["type"] == "round_start":
            round_no = data.get("round", (round_no or 0) + 1)
        if event["type"] == "rereview":
            stage = "REREVIEW"
        if event["type"] == "chair_start":
            stage = "DELIBERATING"
    return stage, round_no


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _axis_of(item: dict, axes: set[str]) -> str | None:
    for key in _AXIS_KEYS:
        if item.get(key) in axes:
            return item[key]
    return None


def score_map(raw: Any, axes: set[str]) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    if isinstance(raw, dict):
        for key, value in raw.items():
            if key in axes:
                out[key] = _number(value.get("score") if isinstance(value, dict) else value)
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict) and (axis := _axis_of(item, axes)):
                out[axis] = _number(item.get("score"))
    return out


def axis_details(node: Any, axes: set[str], found: dict[str, dict] | None = None) -> dict[str, dict]:
    """Find the per-axis blocks (justification, evidence...) anywhere in the model output."""
    found = {} if found is None else found
    if isinstance(node, dict):
        axis = _axis_of(node, axes)
        if axis and any(k in node for k in ("justification", "evidence", "rationale")):
            found.setdefault(axis, node)
        for key, value in node.items():
            if key in axes and isinstance(value, dict) and (
                    "justification" in value or "evidence" in value):
                found.setdefault(key, value)
            axis_details(value, axes, found)
    elif isinstance(node, list):
        for value in node:
            axis_details(value, axes, found)
    return found


def evidence_list(raw: Any) -> list[dict]:
    if raw is None:
        return []
    items = raw if isinstance(raw, list) else [raw]
    out = []
    for item in items:
        if isinstance(item, str):
            out.append({"quote": item, "locator": None, "verified": None})
        elif isinstance(item, dict):
            out.append({
                "quote": item.get("quote") or item.get("text") or item.get("excerpt"),
                "locator": item.get("locator") or item.get("section_id") or item.get("section"),
                "verified": item.get("verified"),
            })
    return out


def quote_checks(evaluation: dict, axis_id: str, evidence: list[dict]) -> list[dict]:
    """Add ``quote_check`` ("found" / "not_found" / None) to each evidence item, read-only.

    The engine's validator stored a warning for every quote it could not find in the proposal text. A
    quote with no such warning was found. That reading is used only when the stored counts agree
    (verified + not found = total); otherwise the answer stays None ("not known").
    """
    warnings = [w for w in (evaluation.get("warnings") or []) if isinstance(w, str)]
    missing = [w for w in warnings if "quote not found verbatim in package" in w]
    total, verified = evaluation.get("total_quotes"), evaluation.get("verified_quotes")
    consistent = (isinstance(total, int) and isinstance(verified, int)
                  and verified + len(missing) == total)
    out = []
    for item in evidence:
        quote = item.get("quote")
        check = None
        if consistent and isinstance(quote, str) and quote:
            marker = f"{axis_id}: quote not found verbatim in package: '{quote[:60]}'"
            check = "not_found" if marker in warnings else "found"
        out.append({**item, "quote_check": check})
    return out


def _text_list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    return [v.strip() for v in value if isinstance(v, str) and v.strip()] if isinstance(value, list) else []


def _find_key(node: Any, names: tuple[str, ...]) -> Any:
    if isinstance(node, dict):
        for name in names:
            if node.get(name) is not None:
                return node[name]
        for value in node.values():
            hit = _find_key(value, names)
            if hit is not None:
                return hit
    elif isinstance(node, list):
        for value in node:
            hit = _find_key(value, names)
            if hit is not None:
                return hit
    return None


def final_evaluations(run_dir: Path) -> dict[str, dict]:
    """The highest-round evaluation of every evaluator."""
    latest: dict[str, dict] = {}
    for path in sorted((run_dir / "evaluations").glob("*.json")):
        data = read_json(path)
        eid = data.get("evaluator_id")
        if eid and (eid not in latest or data.get("round", 1) >= latest[eid].get("round", 1)):
            latest[eid] = data
    return dict(sorted(latest.items()))


def threshold_status(consensus: dict, axis_id: str) -> str | None:
    table = consensus.get("thresholds") or {}
    if isinstance(table, dict):
        entry = table.get(axis_id)
        if entry is None and isinstance(table.get("axis"), dict):
            entry = table["axis"].get(axis_id)
        if entry is None and isinstance(table.get("axes"), (dict, list)):
            entry = threshold_status_entry(table["axes"], axis_id)
    else:
        entry = threshold_status_entry(table, axis_id)
    if isinstance(entry, dict):
        entry = entry.get("status") or entry.get("result") or entry.get("chip")
    if not isinstance(entry, str):
        return None
    text = entry.lower()
    for word in ("split", "below", "meets"):
        if word in text:
            return word
    return text


def threshold_status_entry(table: Any, axis_id: str) -> Any:
    if isinstance(table, dict):
        return table.get(axis_id)
    return next((e for e in table or [] if isinstance(e, dict)
                 and _axis_of(e, {axis_id})), None)


def median(values: list[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return statistics.median(present) if present else None


def mean(values: list[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return round(statistics.fmean(present), 4) if present else None


def _first_number(source: Any, names: tuple[str, ...]) -> float | None:
    if isinstance(source, dict):
        for name in names:
            value = _number(source.get(name))
            if value is not None:
                return value
    return None


def totals(consensus: dict, framework: dict, evaluations: dict[str, dict]) -> dict:
    if consensus.get("status") != "VALID":
        return {"total_median": None, "total_mean": None, "threshold": framework.get("overall_threshold")}
    axes = [c["id"] for c in framework["criteria"]]
    per_eval = [score_map(e.get("scores"), set(axes)) for e in evaluations.values()]
    indicative = consensus.get("indicative")
    total_median = _first_number(indicative, ("total_median", "median_total", "total_of_medians", "total"))
    total_mean = _first_number(indicative, ("total_mean", "mean_total", "total_of_means"))
    summed = "sum" in str(framework.get("aggregation") or "").lower()
    overall = [_number(e.get("overall_score")) for e in evaluations.values()]
    if total_median is None:
        if summed:
            parts = [median([s.get(a) for s in per_eval]) for a in axes]
            total_median = sum(parts) if parts and None not in parts else None
        else:
            total_median = median(overall)
    if total_mean is None:
        if summed:
            parts = [mean([s.get(a) for s in per_eval]) for a in axes]
            total_mean = round(sum(parts), 4) if parts and None not in parts else None
        else:
            total_mean = mean(overall)
    return {"total_median": total_median, "total_mean": total_mean,
            "threshold": framework.get("overall_threshold")}


_CHAIR_SECTIONS = (
    ("disagreements", ("disagree",)),
    ("agreements", ("agree",)),
    ("minority_views", ("minority",)),
    ("omitted_evidence", ("omitted", "omission")),
    ("residual_risks", ("risk",)),
)


def chair_view(chair: Any) -> dict:
    view: dict[str, Any] = {name: [] for name, _ in _CHAIR_SECTIONS}
    other: dict[str, Any] = {}
    if isinstance(chair, dict):
        body = chair.get("output") if isinstance(chair.get("output"), dict) else chair
        for key, value in body.items():
            name = next((n for n, words in _CHAIR_SECTIONS
                         if any(w in key.lower() for w in words)), None)
            if name is None or isinstance(value, bool):
                other[key] = value
            elif isinstance(value, list):
                strength = next((w for w in ("strong", "moderate") if key.startswith(w)), None)
                view[name].extend(f"{strength.title()}: {v}" if strength else v for v in value)
            elif value:
                view[name].append(value)
    view["other"] = other
    return view


def result_view(run_dir: Path, consensus: dict, framework: dict,
                evaluators_meta: list[dict]) -> dict:
    evaluations = final_evaluations(run_dir)
    axes = {c["id"] for c in framework["criteria"]}
    scores = {eid: score_map(e.get("scores"), axes) for eid, e in evaluations.items()}

    criteria = []
    for c in framework["criteria"]:
        values = {eid: s.get(c["id"]) for eid, s in scores.items()}
        criteria.append({
            "axis_id": c["id"], "name": c["name"], "threshold": c.get("threshold"),
            "scores": values,
            "median": median(list(values.values())),
            "mean": mean(list(values.values())),
            "status": threshold_status(consensus, c["id"]),
        })

    meta = {m["id"]: m for m in evaluators_meta}
    recommendations = consensus.get("evaluator_recommendation") or {}
    reliability = consensus.get("reliability") or consensus.get("ers") or {}
    evaluators = []
    for eid, evaluation in evaluations.items():
        details = axis_details(evaluation, axes)
        score = _find_key(evaluation, ("ers", "reliability", "reliability_score"))
        if score is None and isinstance(reliability, dict):
            score = reliability.get(eid)
        if isinstance(score, dict):
            score = score.get("score", score.get("ers"))
        output = evaluation.get("output") if isinstance(evaluation.get("output"), dict) else {}
        evaluators.append({
            **{k: meta.get(eid, {}).get(k) for k in ("provider", "model")},
            # read-only additions for the downloadable report: the reviewer's own overall lists
            "strengths": _text_list(output.get("principal_strengths")),
            "weaknesses": _text_list(output.get("principal_weaknesses")),
            "critical_assumptions": _text_list(output.get("critical_assumptions")),
            "improvement": output.get("most_important_improvement")
            if isinstance(output.get("most_important_improvement"), str) else None,
            "reviewer_confidence": output.get("confidence") if isinstance(output.get("confidence"), str) else None,
            "id": eid,
            "is_chair": meta.get(eid, {}).get("is_chair", False),
            "round": evaluation.get("round"),
            "overall_score": evaluation.get("overall_score"),
            "recommendation": (recommendations.get(eid) if isinstance(recommendations, dict) else None)
            or _find_key(evaluation, ("recommendation",)),
            "reliability": score,
            "verified_quotes": evaluation.get("verified_quotes"),
            "total_quotes": evaluation.get("total_quotes"),
            "criteria": [{
                "axis_id": c["id"], "name": c["name"],
                "score": scores[eid].get(c["id"]),
                "justification": details.get(c["id"], {}).get("justification")
                or details.get(c["id"], {}).get("rationale"),
                "evidence": quote_checks(evaluation, c["id"],
                                         evidence_list(details.get(c["id"], {}).get("evidence"))),
            } for c in framework["criteria"]],
        })

    overall = consensus.get("overall")
    valid = consensus.get("status") == "VALID"
    return {
        "invalid_reasons": consensus.get("invalid_reasons") or [],
        "final_recommendation": consensus.get("final_recommendation") if valid else None,
        "pcs": consensus.get("pcs"),
        "cv": overall.get("cv") if isinstance(overall, dict) else consensus.get("cv"),
        "pci": consensus.get("pci"),
        "confidence": consensus.get("confidence"),
        "rounds_used": consensus.get("rounds_used"),
        "indicative": totals(consensus, framework, evaluations),
        "notes": consensus.get("notes") or [],
        "triggers": consensus.get("triggers") or [],
        "minority_flags": consensus.get("minority_flags") or [],
        "label_map": consensus.get("label_map") or {},
        "chair": chair_view(consensus.get("chair")),
        "criteria": criteria,
        "evaluators": evaluators,
        "consensus": consensus,
    }
