"""Threshold checks and the indicative total, computed in code from the evaluators' axis scores.

These are CASI summaries, not official Horizon Europe results. Thresholds apply to unweighted scores;
ranking weights (for example Impact x1.5 for Innovation Actions) only ever affect the ranking figure.
The median is used as the indicative axis score: with five evaluators it is always one of their own scores.
"""
from __future__ import annotations

from collections.abc import Sequence

from pentagent.consensus import stats
from pentagent.protocol import Protocol
from pentagent.schemas import Evaluation, IndicativeResult, ThresholdCheck

NOTE = (
    "Indicative CASI summary computed in code from the evaluators' criterion scores. It is not an official "
    "evaluation result, score or funding probability; thresholds and weights come from the protocol, which "
    "must be checked against the call's official documents."
)

def threshold_checks(evaluations:Sequence[Evaluation],protocol: Protocol) -> dict[str , ThresholdCheck]:
    out: dict[str,ThresholdCheck] = {}
    for d in protocol.dimensions:
        if d.threshold is None:
            continue
        vals = {e.evaluator_id: float(e.scores[d.id]) for e in evaluations}
        xs = list(vals.values())
        below = sorted(i for i , v in vals.items() if v < d.threshold)
        n_meeting = len(vals) - len(below)
        med = stats.median(xs)
        out[d.id] = ThresholdCheck(
            threshold=d.threshold,
            median = med,
            mean = stats.mean(xs),
            n_meeting= n_meeting,
            n_below=len(below),
            status = "meets" if not below else ("below" if n_meeting == 0 else "split"),
            median_meets=med>=d.threshold,
            evaluators_below=below,
        )
    return out

def indicative_result(evaluations:Sequence[Evaluation], protocol: Protocol , checks: dict[str,ThresholdCheck]) -> IndicativeResult | None:
    if not protocol.has_criteria_rules:
        return None
    sc = protocol.scoring
    totals = {e.evaluator_id: float(e.overall_score) for e in evaluations}
    xs = list(totals.values())
    res = IndicativeResult(
        aggregation=sc.aggregation,
        evaluator_totals=totals,
        mean_total=stats.mean(xs),
        median_total=stats.median(xs),
        note = NOTE,
    )
    if sc.overall_threshold is not None:
        res.overall_threshold = sc.overall_threshold
        res.total_n_meeting = sum(1 for x in xs if x >= sc.overall_threshold)
        res.median_total_meets = res.median_total_meets >= sc.overall_threshold
    if checks:
        res.all_criteria_meet_by_median = all(c.median_meets for c in checks.values())
    if protocol.has_weights:
        ranks = {e.evaluator_id: float(e.ranking_score) for e in evaluations if e.ranking_score is not None}
        if len(ranks) == len(evaluations):
            res.ranking_scores = ranks
            res.mean_ranking = stats.mean(list(ranks.values()))
            res.median_ranking = stats.median(list(ranks.values()))
    return res