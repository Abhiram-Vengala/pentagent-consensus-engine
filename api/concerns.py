"""The main concerns of a finished run, as short data for the results screen.

Plain code over what the evaluators stored (the same sentences the summary report uses). No model is called,
nothing is rewritten and no score is changed.
"""
from __future__ import annotations

from . import esr_report
from . import esr_synthesis as synth

LIMIT = 3


def build(data: dict, limit: int = LIMIT) -> dict:
    """``data`` comes from esr_report.assemble, which refuses runs without a valid result."""
    result = data["result"]
    criteria = result.get("criteria") or []
    dims = {d.get("id"): d for d in (data.get("protocol") or {}).get("dimensions") or [] if isinstance(d, dict)}
    info = [{"name": esr_report.one_line(c["name"]),
             "aspects": [esr_report.one_line(a) for a in (dims.get(c["axis_id"]) or {}).get("aspects") or []]}
            for c in criteria]
    evaluators = result.get("evaluators") or []

    # Only what an evaluator wrote as a weakness or an improvement: a justification can be praise.
    pairs: dict[int | None, list] = {}
    for e in evaluators:
        who = str(e.get("id"))
        loose = [(t, "weakness") for t in e.get("weaknesses") or []] + [(e.get("improvement"), "improvement")]
        for text, kind in loose:
            text = esr_report.one_line(text)
            if text:
                pairs.setdefault(synth.assign(text, info), []).append((who, text, kind))

    def urgency(index: int | None) -> int:
        if index is None:
            return 1
        median, mark = criteria[index].get("median"), criteria[index].get("threshold")
        return 0 if median is not None and mark is not None and median < mark else 1

    # the most widely shared points first; a criterion below its pass mark wins a tie
    ranked = sorted(((index, p) for index, found in pairs.items() for p in synth.candidates(found)),
                    key=lambda t: (-t[1].support, urgency(t[0]), t[1].kind != "weakness", t[1].order))
    chosen: list[dict] = []
    for index, point in ranked:
        if len(chosen) == limit:
            break
        if any(synth.similarity(point.text, c["text"]) >= synth.SAME for c in chosen):
            continue
        c = criteria[index] if index is not None else None
        chosen.append({"criterion_id": c["axis_id"] if c else None,
                       "criterion": esr_report.one_line(c["name"]) if c else None,
                       "text": point.text, "raised_by": point.support, "evaluators": len(evaluators)})
    return {"concerns": chosen}
