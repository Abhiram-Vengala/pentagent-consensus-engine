"""All data contracts.

Two families:
* *Wire* models: exactly what an LLM must return. They use the strictest common subset of JSON
  Schema (every field required, no defaults, no numeric/length constraints, additionalProperties
  false) so that all providers' structured-output modes accept them. Ranges and business rules are
  enforced afterwards in ``validation`` (blueprint section 2).
* Stored models: evaluations, consensus result and so on, produced by our own code.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- information package
class Section(Strict):
    id: str
    title: str = ""
    text: str


class InformationPackage(Strict):
    package_id: str
    title: str
    subject: str
    sections: list[Section]
    metadata: dict[str, str] = Field(default_factory=dict)

    def full_text(self) -> str:
        return "\n\n".join(s.text for s in self.sections)

    def sha256(self) -> str:
        return sha256_text(canonical_json(self.model_dump()))

    def render(self) -> str:
        parts = []
        for s in self.sections:
            head = f'<section id="{s.id}" title="{s.title}">'
            parts.append(f"{head}\n{s.text}\n</section>")
        return "\n".join(parts)


# ---------------------------------------------------------------- wire models (LLM output)
class EvidenceRef(Strict):
    quote: str
    locator: str


class DimensionAssessment(Strict):
    dimension_id: str
    # int | float keeps whole scores as ints (research stays byte-identical) and allows half marks.
    # The wire schema sent to providers is narrowed per protocol: see evaluator_wire_schema().
    score: int | float
    justification: str
    evidence: list[EvidenceRef]


class EvaluatorOutput(Strict):
    dimensions: list[DimensionAssessment]
    principal_strengths: list[str]
    principal_weaknesses: list[str]
    critical_assumptions: list[str]
    most_important_improvement: str
    recommendation: str
    recommendation_justification: str
    confidence: Literal["high", "medium", "low"]
    confidence_reason: str
    self_reported_overall_score: float


class Disagreement(Strict):
    dimension_id: str
    summary: str
    evidence_assessment: Literal[
        "directly_supported", "indirectly_supported", "weakly_supported", "unsupported"
    ]
    better_supported_position: str  # an evaluator label, or "none"
    resolved: bool


class MinorityView(Strict):
    evaluator_label: str
    dimension_id: str
    position: str
    chair_assessment: str


class OmittedEvidence(Strict):
    evaluator_label: str
    dimension_id: str
    description: str


class ChairOutput(Strict):
    information_package_summary: str
    strong_agreement: list[str]
    moderate_agreement: list[str]
    disagreements: list[Disagreement]
    shared_assumptions: list[str]
    divergent_assumptions: list[str]
    unsupported_assumptions: list[str]
    bias_screen: list[str]
    minority_views: list[MinorityView]
    omitted_evidence: list[OmittedEvidence]
    residual_risks: list[str]
    final_recommendation: str
    justification: str


def wire_schema(model: type[BaseModel]) -> dict:
    """JSON Schema for provider structured-output modes (strict subset)."""
    schema = model.model_json_schema()
    _strip(schema)
    return schema


def evaluator_wire_schema(integer_scores: bool) -> dict:
    """Wire schema for EvaluatorOutput with the score type narrowed to what the protocol allows.

    Integer scale -> {"type": "integer"} (identical to the v1.0 schema); stepped scale -> "number".
    Step multiples and range are enforced afterwards in ``validation``, as for every other business rule.
    """
    schema = wire_schema(EvaluatorOutput)
    schema["$defs"]["DimensionAssessment"]["properties"]["score"] = {
        "type": "integer" if integer_scores else "number"
    }
    return schema


def _strip(node: Any) -> None:
    if isinstance(node, dict):
        node.pop("title", None)
        node.pop("default", None)
        if node.get("type") == "object":
            node["additionalProperties"] = False
            node["required"] = list(node.get("properties", {}).keys())
        for v in node.values():
            _strip(v)
    elif isinstance(node, list):
        for v in node:
            _strip(v)


# ---------------------------------------------------------------- stored models
class CallRecord(Strict):
    seq: int
    evaluator_id: str
    kind: str  # evaluator | chair
    round: int
    attempt: int
    provider: str
    requested_model: str
    resolved_model: str | None = None
    endpoint: str | None = None
    temperature: float | None = None
    seed: int | None = None
    request_fingerprint: str
    stop_reason: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_s: float | None = None
    error: str | None = None
    outcome: str = "ok"  # ok | provider_error | invalid_output | refused | truncated


class ReliabilityScore(Strict):
    """Deterministic Evaluator Reliability Score (RFC 2.7). The RFC lists the four measures but no
    formula; this is our v0 definition (see docs): mean of the four components, 0-100."""

    citation_support: float
    evidence_coverage: float
    internal_consistency: float
    reasoning_completeness: float
    ers: float


class Evaluation(Strict):
    evaluation_id: str
    evaluator_id: str
    provider: str
    model: str
    round: int
    protocol_id: str
    package_sha256: str
    output: EvaluatorOutput
    overall_score: float  # computed by code (mean or total of the axes, per protocol.scoring.aggregation)
    scores: dict[str, int | float]
    ranking_score: float | None = None  # weighted total, only when the protocol defines axis weights
    warnings: list[str] = Field(default_factory=list)
    verified_quotes: int = 0
    total_quotes: int = 0
    reliability: ReliabilityScore | None = None


class StatBlock(Strict):
    n: int
    mean: float
    sd: float
    cv: float | None
    minimum: float
    maximum: float
    range: float
    dci: float | None = None
    dci_label: str | None = None


class TriggerHit(Strict):
    trigger: str
    detail: str
    evaluators: list[str]


class MinorityFlag(Strict):
    evaluator_id: str
    reason: str


class ThresholdCheck(Strict):
    """Code-computed check of one axis against its threshold (never produced by an LLM)."""

    threshold: float
    median: float
    mean: float
    n_meeting: int
    n_below: int
    status: Literal["meets", "below", "split"]  # split = evaluators fall on both sides of the threshold
    median_meets: bool
    evaluators_below: list[str]


class IndicativeResult(Strict):
    """CASI indicative summary of the evaluators' axis scores. Not an official evaluation result."""

    aggregation: str
    evaluator_totals: dict[str, float]
    mean_total: float
    median_total: float
    overall_threshold: float | None = None
    total_n_meeting: int | None = None
    median_total_meets: bool | None = None
    all_criteria_meet_by_median: bool | None = None
    ranking_scores: dict[str, float] | None = None
    mean_ranking: float | None = None
    median_ranking: float | None = None
    note: str


class ConsensusResult(Strict):
    consensus_id: str
    run_id: str
    status: Literal["VALID", "INVALID"]
    invalid_reasons: list[str] = Field(default_factory=list)
    profile: str
    is_development: bool
    protocol_id: str
    package_sha256: str
    rounds_used: int
    overall: StatBlock | None = None
    pcs: float | None = None
    pci: float | None = None
    pci_rating: str | None = None
    confidence: str | None = None
    consensus_achieved: bool | None = None
    score_spread_ok: bool | None = None
    context_reveal_recommended: bool | None = None
    per_dimension: dict[str, StatBlock] = Field(default_factory=dict)
    thresholds: dict[str, ThresholdCheck] = Field(default_factory=dict)  # per axis, when thresholds are defined
    indicative: IndicativeResult | None = None  # totals / weighted ranking, when the protocol defines them
    evaluator_overall: dict[str, float] = Field(default_factory=dict)
    evaluator_recommendation: dict[str, str] = Field(default_factory=dict)
    triggers: list[TriggerHit] = Field(default_factory=list)
    minority_flags: list[MinorityFlag] = Field(default_factory=list)
    icc: dict[str, float] | None = None
    icc_note: str = ""
    label_map: dict[str, str] = Field(default_factory=dict)  # Chair label -> evaluator id
    chair: ChairOutput | None = None
    final_recommendation: str | None = None
    notes: list[str] = Field(default_factory=list)
