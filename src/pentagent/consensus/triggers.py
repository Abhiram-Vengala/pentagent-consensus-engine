"""Re-evaluation trigger rules (RFC 6.3.5) and minority-view detection (RFC 6.3.6).

Trigger 7 (low-confidence consensus, CV > 10%) is identical to Trigger 1 and is merged into T1.
Trigger 4 (material omission) comes from the Chair and is handled by the runner.
Triggers 5/6 (new evidence / protocol error) are external events, not computed here.

v1.1 per-axis triggers (only when ``protocol.scoring.per_axis_triggers`` is on, so research is unchanged):
  A1  the spread on one axis (max - min) exceeds ``axis_range_max_points``
  A2  evaluators fall on both sides of an axis threshold (``threshold_straddle``)
  A3  one evaluator is at least ``axis_outlier_points_from_median`` from the axis median
An overall average can hide a split around a threshold, so these look at each axis separately.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from pentagent.consensus import stats
from pentagent.protocol import Protocol
from pentagent.schemas import Evaluation, MinorityFlag, TriggerHit


def stat_triggers(
    overall: Mapping[str, float], recs: Mapping[str, str], protocol: Protocol
) -> list[TriggerHit]:
    ids = list(overall)
    xs = [overall[i] for i in ids]
    hits: list[TriggerHit] = []
    ddof = protocol.statistics.sd_ddof

    c = stats.cv(xs, ddof)
    if c is not None and c > protocol.statistics.cv_consensus_max:
        hits.append(
            TriggerHit(
                trigger="T1",
                detail=f"CV {c:.1%} exceeds {protocol.statistics.cv_consensus_max:.0%}: insufficient consensus",
                evaluators=ids,
            )
        )

    zs = dict(zip(ids, stats.zscores(xs, ddof)))
    med = stats.median(xs)
    limit = protocol.outlier_points()  # absolute points, or a fraction of the overall span
    t2: dict[str, str] = {}
    for i in ids:
        if abs(zs[i]) >= protocol.triggers.outlier_z:
            t2[i] = f"|z|={abs(zs[i]):.2f} >= {protocol.triggers.outlier_z}"
        elif abs(overall[i] - med) >= limit:
            t2[i] = f"{abs(overall[i] - med):.2f} points from median >= {limit:g}"
    if t2:
        hits.append(
            TriggerHit(
                trigger="T2",
                detail="; ".join(f"{k}: {v}" for k, v in t2.items()),
                evaluators=list(t2),
            )
        )

    ranks = {i: protocol.rank(recs[i]) for i in ids if recs.get(i) in protocol.recommendations}
    if ranks:
        gap = max(ranks.values()) - min(ranks.values())
        if gap >= protocol.triggers.recommendation_rank_gap:
            lo = [i for i, r in ranks.items() if r == min(ranks.values())]
            hi = [i for i, r in ranks.items() if r == max(ranks.values())]
            hits.append(
                TriggerHit(
                    trigger="T3",
                    detail=f"recommendation conflict (rank gap {gap}): "
                    f"{protocol.recommendations[min(ranks.values())]} vs "
                    f"{protocol.recommendations[max(ranks.values())]}",
                    evaluators=sorted(set(lo + hi)),
                )
            )
    return hits


def minority_flags(overall: Mapping[str, float], protocol: Protocol) -> list[MinorityFlag]:
    ids = list(overall)
    xs = [overall[i] for i in ids]
    m = stats.mean(xs)
    zs = dict(zip(ids, stats.zscores(xs, protocol.statistics.sd_ddof)))
    flags = []
    for i in ids:
        reasons = []
        if abs(zs[i]) > protocol.triggers.minority_z:
            reasons.append(f"|z|={abs(zs[i]):.2f} > {protocol.triggers.minority_z}")
        if m > 0 and abs(overall[i] - m) / m > protocol.triggers.minority_pct:
            reasons.append(f"{abs(overall[i] - m) / m:.0%} deviation > {protocol.triggers.minority_pct:.0%}")
        if reasons:
            flags.append(MinorityFlag(evaluator_id=i, reason="; ".join(reasons)))
    return flags


def axis_triggers(evaluations: Sequence[Evaluation], protocol: Protocol) -> list[TriggerHit]:
    """Per-axis re-review triggers A1-A3. Returns [] unless the protocol turns them on."""
    sc = protocol.scoring
    if not sc.per_axis_triggers:
        return []
    hits: list[TriggerHit] = []
    for d in protocol.dimensions:
        vals = {e.evaluator_id: float(e.scores[d.id]) for e in evaluations}
        xs = list(vals.values())
        lo, hi = min(xs), max(xs)

        if sc.axis_range_max_points is not None and hi - lo > sc.axis_range_max_points:
            ends = sorted(i for i, v in vals.items() if v in (lo, hi))
            hits.append(TriggerHit(
                trigger="A1",
                detail=f"{d.id}: scores range {lo:g}-{hi:g} ({hi - lo:g} points) > {sc.axis_range_max_points:g}",
                evaluators=ends,
            ))

        if sc.threshold_straddle and d.threshold is not None:
            below = sorted(i for i, v in vals.items() if v < d.threshold)
            meets = sorted(i for i, v in vals.items() if v >= d.threshold)
            if below and meets:
                # re-review the smaller side; on a tie (only possible with an even panel) the side below
                minority = below if len(below) <= len(meets) else meets
                hits.append(TriggerHit(
                    trigger="A2",
                    detail=(f"{d.id}: evaluators split around threshold {d.threshold:g} "
                            f"({len(below)} below, {len(meets)} at or above)"),
                    evaluators=minority,
                ))

        if sc.axis_outlier_points_from_median is not None:
            med = stats.median(xs)
            far = sorted(i for i, v in vals.items() if abs(v - med) >= sc.axis_outlier_points_from_median)
            if far:
                hits.append(TriggerHit(
                    trigger="A3",
                    detail=(f"{d.id}: {', '.join(far)} at least {sc.axis_outlier_points_from_median:g} points "
                            f"from the axis median {med:g}"),
                    evaluators=far,
                ))
    return hits
