"""Compare two finished runs from the stored scores (computed here, not in the browser)."""
from __future__ import annotations

from . import db, engine, results
from .errors import ApiError
from .service import Service


def _load(service: Service, run_id: str) -> dict:
    run, consensus = service._finished(run_id)
    with service.connect() as con:
        summary = db.row(con, "SELECT * FROM run_results WHERE run_id=?", (run_id,))
        scores = db.rows(con, "SELECT evaluator_id, axis_id, score FROM run_scores "
                              "WHERE run_id=? ORDER BY evaluator_id, round", (run_id,))
    table: dict[str, dict[str, float | None]] = {}
    for item in scores:
        table.setdefault(item["axis_id"], {})[item["evaluator_id"]] = item["score"]
    return {"run": run, "consensus": consensus, "summary": summary, "scores": table,
            "models": [(e["id"], e["model"]) for e in service._evaluators(run)]}


def _delta(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else round(b - a, 4)


def _side(data: dict) -> dict:
    return {"run_id": data["run"]["id"], "version": data["run"]["version"],
            "profile": data["run"]["profile"], "status": data["run"]["status"],
            "total_median": data["summary"]["total_median"],
            "recommendation": data["summary"]["recommendation"]}


def compare(service: Service, a_id: str, b_id: str) -> dict:
    a, b = _load(service, a_id), _load(service, b_id)
    if (a["run"]["protocol_id"], a["run"]["protocol_sha256"]) != (
            b["run"]["protocol_id"], b["run"]["protocol_sha256"]):
        raise ApiError(409, "protocols_differ",
                       "These runs used different frameworks and cannot be compared.")
    framework = engine.framework_summary(engine.load_protocol(a["run"]["protocol_id"]))
    criteria = []
    for c in framework["criteria"]:
        left, right = a["scores"].get(c["id"], {}), b["scores"].get(c["id"], {})
        median_a = results.median(list(left.values()))
        median_b = results.median(list(right.values()))
        status_a = results.threshold_status(a["consensus"], c["id"])
        status_b = results.threshold_status(b["consensus"], c["id"])
        criteria.append({
            "axis_id": c["id"], "name": c["name"], "threshold": c.get("threshold"),
            "median_a": median_a, "median_b": median_b, "delta": _delta(median_a, median_b),
            "status_a": status_a, "status_b": status_b, "status_changed": status_a != status_b,
            "by_evaluator": [
                {"evaluator_id": eid, "a": left.get(eid), "b": right.get(eid),
                 "delta": _delta(left.get(eid), right.get(eid))}
                for eid in sorted(set(left) | set(right))],
        })

    warnings = []
    if a["run"]["proposal_id"] != b["run"]["proposal_id"]:
        warnings.append("These runs belong to different proposals.")
    if a["run"]["profile"] != b["run"]["profile"]:
        warnings.append(f"Different profiles: {a['run']['profile']} and {b['run']['profile']}.")
    if a["models"] != b["models"]:
        warnings.append("The two runs used different models.")
    if "fake" in (a["run"]["profile"], b["run"]["profile"]):
        warnings.append("Fake scores come from a hash of the text. This shows that the mechanism "
                        "works, not that an edit improved or weakened the proposal.")
    for side, data in (("A", a), ("B", b)):
        if data["run"]["status"] == "INVALID":
            warnings.append(f"Run {side} is INVALID.")

    return {
        "a": _side(a), "b": _side(b), "criteria": criteria,
        "total_delta": _delta(a["summary"]["total_median"], b["summary"]["total_median"]),
        "scale": framework["scale"], "aggregation": framework["aggregation"], "warnings": warnings,
        "label": "Indicative, not an official evaluation result",
    }
