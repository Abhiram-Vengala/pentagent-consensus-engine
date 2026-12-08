"""Turn validated evaluations into consensus metrics. Pure code, no LLM, no mutation of scores."""
from __future__ import annotations

from collections.abc import Sequence

from pentagent.consensus import official, stats, triggers
from pentagent.protocol import Protocol
from pentagent.schemas import ConsensusResult, Evaluation


def compute_metrics(
    evaluations: Sequence[Evaluation],
    protocol: Protocol,
    *,
    run_id: str,
    profile: str,
    is_development: bool,
    package_sha256: str,
    rounds_used: int,
) -> ConsensusResult:
    res = ConsensusResult(
        consensus_id=f"cons_{run_id}",
        run_id=run_id,
        status="VALID",
        profile=profile,
        is_development=is_development,
        protocol_id=protocol.protocol_id,
        package_sha256=package_sha256,
        rounds_used=rounds_used,
    )
    ids = [e.evaluator_id for e in evaluations]
    if len(evaluations) != 5 or len(set(ids)) != 5:
        res.status = "INVALID"
        res.invalid_reasons.append(f"expected 5 distinct evaluations, got {len(evaluations)}")
        return res
    if {e.package_sha256 for e in evaluations} != {package_sha256}:
        res.status = "INVALID"
        res.invalid_reasons.append("evaluations were not all produced from the identical package")
        return res
    if {e.protocol_id for e in evaluations} != {protocol.protocol_id}:
        res.status = "INVALID"
        res.invalid_reasons.append("protocol mismatch across evaluations")
        return res

    ddof = protocol.statistics.sd_ddof
    overall = {e.evaluator_id: e.overall_score for e in evaluations}
    xs = list(overall.values())
    res.evaluator_overall = overall
    res.evaluator_recommendation = {e.evaluator_id: e.output.recommendation for e in evaluations}
    res.overall = stats.stat_block(xs, ddof)
    c = res.overall.cv
    if c is None:
        res.status = "INVALID"
        res.invalid_reasons.append("mean score not positive: CV undefined")
        return res

    res.pcs = stats.pcs(res.overall.mean, c)
    res.pci = stats.pci(c)
    res.pci_rating = stats.pci_rating(res.pci)
    res.confidence = stats.confidence_level(
        c, protocol.statistics.cv_high_confidence_max, protocol.statistics.cv_consensus_max
    )
    res.consensus_achieved = c <= protocol.statistics.cv_consensus_max
    res.score_spread_ok = res.overall.range <= protocol.score_spread_max()
    sb = protocol.stage_b_context_reveal
    res.context_reveal_recommended = (
        res.confidence == "Low"
        or res.pcs * protocol.normalised_scale_factor < sb.pcs_below_normalised
        or c > sb.cv_above
    )

    for dim in protocol.dimension_ids:
        res.per_dimension[dim] = stats.stat_block([float(e.scores[dim]) for e in evaluations], ddof)

    res.triggers = triggers.stat_triggers(overall, res.evaluator_recommendation, protocol)
    res.triggers += triggers.axis_triggers(evaluations, protocol)  # [] unless the protocol enables A1-A3
    res.minority_flags = triggers.minority_flags(overall, protocol)

    if protocol.has_criteria_rules:  # thresholds / totals / ranking weights, all computed in code
        res.thresholds = official.threshold_checks(evaluations, protocol)
        res.indicative = official.indicative_result(evaluations, protocol, res.thresholds)

    n_axes = len(protocol.dimension_ids)
    if n_axes >= protocol.scoring.icc_min_axes:
        matrix = [[float(e.scores[dim]) for e in evaluations] for dim in protocol.dimension_ids]
        icc = stats.icc_two_way(matrix)
        if icc:
            res.icc = icc
            res.icc_note = (
                f"Computed across the {n_axes} dimensions of ONE package (informational). ICC is only "
                "meaningful across several packages; see validation studies."
            )
    return res
