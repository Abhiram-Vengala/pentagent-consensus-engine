"""Business-rule validation of evaluator output (what JSON Schema cannot express).

``errors`` are blocking (trigger a repair attempt, then a Level-2 incident). ``warnings`` are kept
in the audit record and feed the Evaluator Reliability Score.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from pentagent.protocol import Protocol
from pentagent.schemas import (
    ChairOutput,
    EvaluatorOutput,
    InformationPackage,
    ReliabilityScore,
)

_WS = re.compile(r"\s+")
_SENT = re.compile(r"[.!?]+(?:\s+|$)")


def norm(text: str) -> str:
    return _WS.sub(" ", text).strip().lower()


def count_sentences(text: str) -> int:
    return len([s for s in _SENT.split(text.strip()) if s.strip()])


def _tidy(x: int | float) -> int | float:
    """Whole scores stay ints (so integer-scale runs serialise exactly as in v1.0); halves stay floats."""
    return int(x) if float(x).is_integer() else float(x)


def _on_step(score: float, lo: float, step: float) -> bool:
    k = (score - lo) / step
    return abs(k - round(k)) <= 1e-9


@dataclass
class ValidationResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    scores: dict[str, int | float] = field(default_factory=dict)
    overall: float | None = None
    ranking: float | None = None
    verified_quotes: int = 0
    total_quotes: int = 0
    dims_with_verified_evidence: int = 0
    sentence_ok_dims: int = 0

    @property
    def ok(self) -> bool:
        return not self.errors


def validate_evaluation(
    out: EvaluatorOutput, protocol: Protocol, package: InformationPackage
) -> ValidationResult:
    r = ValidationResult()
    lo, hi, step = protocol.scale.min, protocol.scale.max, protocol.scale.step
    expected = protocol.dimension_ids
    seen: set[str] = set()
    haystack = norm(package.full_text())
    section_ids = {s.id for s in package.sections}

    for d in out.dimensions:
        if d.dimension_id not in expected:
            r.errors.append(f"unknown dimension_id '{d.dimension_id}'")
            continue
        if d.dimension_id in seen:
            r.errors.append(f"duplicate dimension '{d.dimension_id}'")
            continue
        seen.add(d.dimension_id)
        if isinstance(d.score, bool) or not (lo <= d.score <= hi):
            r.errors.append(f"{d.dimension_id}: score {d.score} outside {lo}-{hi}")
        elif not _on_step(d.score, lo, step):
            r.errors.append(f"{d.dimension_id}: score {d.score} is not a multiple of {step:g} on the {lo}-{hi} scale")
        else:
            r.scores[d.dimension_id] = _tidy(d.score)
        if not d.justification.strip():
            r.errors.append(f"{d.dimension_id}: empty justification")
        elif 2 <= count_sentences(d.justification) <= 4:
            r.sentence_ok_dims += 1
        else:
            r.warnings.append(
                f"{d.dimension_id}: justification has {count_sentences(d.justification)} sentences (expected 2-4)"
            )
        verified_here = 0
        for ev in d.evidence:
            r.total_quotes += 1
            q = norm(ev.quote)
            if q and q in haystack:
                r.verified_quotes += 1
                verified_here += 1
            else:
                r.warnings.append(f"{d.dimension_id}: quote not found verbatim in package: '{ev.quote[:60]}'")
            if ev.locator not in section_ids:
                r.warnings.append(f"{d.dimension_id}: unknown locator '{ev.locator}'")
        if verified_here:
            r.dims_with_verified_evidence += 1
        if not d.evidence:
            r.warnings.append(f"{d.dimension_id}: no evidence cited")

    for missing in [e for e in expected if e not in seen]:
        r.errors.append(f"missing dimension '{missing}'")

    if out.recommendation not in protocol.recommendations:
        r.errors.append(
            f"recommendation '{out.recommendation}' not in allowed {protocol.recommendations}"
        )
    if not out.recommendation_justification.strip():
        r.errors.append("empty recommendation_justification")
    if len(out.principal_strengths) != 5:
        r.warnings.append(f"{len(out.principal_strengths)} strengths (expected 5)")
    if len(out.principal_weaknesses) != 5:
        r.warnings.append(f"{len(out.principal_weaknesses)} weaknesses (expected 5)")

    if not r.errors:
        # computed in code, never by the LLM: mean of the axes (research) or total of the criteria (Horizon)
        if protocol.scoring.aggregation == "sum":
            r.overall = float(sum(r.scores.values()))
        else:
            r.overall = sum(r.scores.values()) / len(expected)
        if protocol.has_weights:  # ranking weights never touch thresholds or the overall figure
            r.ranking = float(sum(d.weight * r.scores[d.id] for d in protocol.dimensions))
        if abs(r.overall - out.self_reported_overall_score) > 0.5:
            r.warnings.append(
                f"self-reported overall {out.self_reported_overall_score} differs from computed {r.overall:.2f}"
            )
    return r


def reliability(v: ValidationResult, n_dims: int) -> ReliabilityScore:
    """Deterministic ERS v0 (components 0-1, ERS 0-100)."""
    citation = v.verified_quotes / v.total_quotes if v.total_quotes else 0.0
    coverage = v.dims_with_verified_evidence / n_dims if n_dims else 0.0
    mismatch = any("self-reported overall" in w for w in v.warnings)
    consistency = 0.0 if mismatch else 1.0
    completeness = v.sentence_ok_dims / n_dims if n_dims else 0.0
    ers = 100.0 * (citation + coverage + consistency + completeness) / 4.0
    return ReliabilityScore(
        citation_support=citation,
        evidence_coverage=coverage,
        internal_consistency=consistency,
        reasoning_completeness=completeness,
        ers=ers,
    )


_LABEL = re.compile(r"Evaluators?\s+([A-E](?:\s*(?:,|and|&|/)\s*[A-E]\b)*)")


def _labels_in(text: str, valid: set[str]) -> list[str]:
    """Find 'Evaluator B' and also plural forms such as 'Evaluators A and D' / 'Evaluators A, B'."""
    found: list[str] = []
    for m in _LABEL.finditer(text):
        for letter in re.findall(r"[A-E]", m.group(1)):
            lab = f"Evaluator {letter}"
            if lab in valid and lab not in found:
                found.append(lab)
    return found


def validate_chair(out: ChairOutput, protocol: Protocol, labels: list[str]) -> list[str]:
    """Validate the Chair output. Models sometimes write a sentence where a label belongs
    (e.g. 'Evaluators A and D are better supported as ...'). We recover the label(s) from the text,
    keep the original wording in the narrative field, and only fail if no valid label can be found."""
    errs = []
    valid = set(labels)
    if out.final_recommendation not in protocol.recommendations:
        errs.append(f"final_recommendation '{out.final_recommendation}' not allowed")
    if not out.justification.strip():
        errs.append("empty justification")
    for d in out.disagreements:
        if d.dimension_id not in protocol.dimension_ids:
            errs.append(f"disagreement on unknown dimension '{d.dimension_id}'")
        v = d.better_supported_position.strip()
        if v.lower() == "none":
            d.better_supported_position = "none"
        elif v not in valid:
            found = _labels_in(v, valid)
            if found:
                d.summary = f"{d.summary} [Chair note: {v}]"
                d.better_supported_position = ", ".join(found)
            else:
                errs.append("better_supported_position must be an evaluator label like 'Evaluator A' "
                            f"or 'none' (put explanations in summary), got '{v[:60]}'")
    for m in out.minority_views:
        if m.evaluator_label not in valid:
            found = _labels_in(m.evaluator_label, valid)
            if found:
                m.position = f"{m.position} [Chair note: {m.evaluator_label}]"
                m.evaluator_label = found[0]
            else:
                errs.append(f"minority view evaluator_label must be one of {sorted(valid)}, "
                            f"got '{m.evaluator_label[:60]}'")
    for o in out.omitted_evidence:
        if o.evaluator_label not in valid:
            found = _labels_in(o.evaluator_label, valid)
            if found:
                o.description = f"{o.description} [Chair note: {o.evaluator_label}]"
                o.evaluator_label = found[0]
            else:
                errs.append(f"omitted-evidence evaluator_label must be one of {sorted(valid)}, "
                            f"got '{o.evaluator_label[:60]}'")
        if o.dimension_id not in protocol.dimension_ids:
            errs.append(f"omitted-evidence entry for unknown dimension '{o.dimension_id}'")
    return errs
