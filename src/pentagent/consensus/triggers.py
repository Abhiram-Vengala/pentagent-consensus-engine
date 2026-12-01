"""Re-evaluation trigger rules (RFC 6.3.5) and minority-view detection (RFC 6.3.6).

Trigger 7 (low-confidence consensus, CV > 10%) is identical to Trigger 1 and is merged into T1.
Trigger 4 (material omission) comes from the Chair and is handled by the runner.
Triggers 5/6 (new evidence / protocol error) are external events, not computed here.
"""
from __future__ import annotations

from collections.abc import Mapping

from pentagent.consensus import stats
from pentagent.protocol import Protocol
from pentagent.schemas import MinorityFlag, TriggerHit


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
    t2: dict[str, str] = {}
    for i in ids:
        if abs(zs[i]) >= protocol.triggers.outlier_z:
            t2[i] = f"|z|={abs(zs[i]):.2f} >= {protocol.triggers.outlier_z}"
        elif abs(overall[i] - med) >= protocol.triggers.outlier_points_from_median:
            t2[i] = (
                f"{abs(overall[i] - med):.2f} points from median "
                f">= {protocol.triggers.outlier_points_from_median}"
            )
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
