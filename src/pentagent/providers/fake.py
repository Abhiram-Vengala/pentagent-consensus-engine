"""Deterministic fake provider for $0 development and tests.

It reads only ``req.meta`` (a side channel) and never the prompt text, so it can simulate bias,
outliers and the failure modes listed in the CASI RFC section 1.9: timeout/rate limit, invalid JSON,
skipped dimension, refusal, truncation, fabricated quotes, and a Chair that flags omitted evidence.

options (per evaluator, in the profile YAML):
  bias: float                 added to every dimension score
  bias_round1_only: bool      bias disappears in re-review rounds (simulates a corrected outlier)
  fail_mode: invalid_json_once | skip_dimension_once | rate_limit_once | refusal_once |
             truncated_once | always_fail | always_invalid
  fabricate_quotes: bool
  chair_flags_omission: bool  Chair reports one omitted-evidence item on its first call
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from pentagent.config import EvaluatorConfig
from pentagent.providers.base import LLMProvider, LLMRequest, LLMResponse, ProviderError
from pentagent.schemas import (
    ChairOutput,
    Disagreement,
    DimensionAssessment,
    EvaluatorOutput,
    EvidenceRef,
    MinorityView,
    OmittedEvidence,
)


def _h(*parts: Any) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest(), 16)


class FakeProvider(LLMProvider):
    name = "fake"

    def __init__(self, cfg: EvaluatorConfig):
        self.cfg = cfg
        self.opt = cfg.options
        self.calls = 0
        self.chair_calls = 0
        self._failed_once: set[str] = set()

    async def complete(self, req: LLMRequest) -> LLMResponse:
        self.calls += 1
        meta = req.meta
        if meta.get("kind") == "chair":
            return self._chair(req)
        return self._evaluate(req)

    # ------------------------------------------------------------------ evaluator
    def _once(self, mode: str) -> bool:
        if self.opt.get("fail_mode") == mode and mode not in self._failed_once:
            self._failed_once.add(mode)
            return True
        return False

    def _evaluate(self, req: LLMRequest) -> LLMResponse:
        m = req.meta
        mode = self.opt.get("fail_mode")
        if mode == "always_fail":
            raise ProviderError("http", "fake: provider down", retryable=True)
        if self._once("rate_limit_once"):
            raise ProviderError("rate_limit", "fake 429", retryable=True)
        if self._once("refusal_once"):
            raise ProviderError("refusal", "fake refusal", retryable=False)
        if self._once("truncated_once"):
            return LLMResponse(text='{"dimensions": [', stop_reason="length", input_tokens=10, output_tokens=5)
        if self._once("invalid_json_once") or mode == "always_invalid":
            return LLMResponse(text="Sure! Here is my evaluation: not json", stop_reason="stop",
                               input_tokens=10, output_tokens=5)

        dims: list[str] = m["dimension_ids"]
        names: dict[str, str] = m["dimension_names"]
        quotes: list[tuple[str, str]] = [tuple(q) for q in m["quotes"]]
        bias = float(self.opt.get("bias", 0))
        if self.opt.get("bias_round1_only") and m.get("round", 1) > 1:
            bias = 0.0
        eid = m["evaluator_id"]
        pkg = m["package_sha256"]
        assessments, scores = [], []
        for d in dims:
            base = 6 + _h(pkg, d) % 3  # 6..8, shared "view" of the package
            jitter = (_h(eid, d) % 3) - 1 if self.opt.get("jitter", True) else 0
            s = int(min(10, max(1, round(base + jitter + bias))))
            scores.append(s)
            q = quotes[_h(pkg, d) % len(quotes)] if quotes else ("", "")
            quote = "This sentence does not appear in the package at all." if self.opt.get("fabricate_quotes") else q[0]
            assessments.append(
                DimensionAssessment(
                    dimension_id=d,
                    score=s,
                    justification=f"The package addresses {names[d]} to a degree reflected by this score. "
                    f"The cited passage is the main supporting evidence.",
                    evidence=[EvidenceRef(quote=quote, locator=q[1])],
                )
            )
        if mode == "skip_dimension_once" and mode not in self._failed_once:
            self._failed_once.add(mode)
            assessments = assessments[:-1]
            scores = scores[:-1]
        overall = sum(scores) / len(dims)
        recs: list[str] = m["recommendations"]
        idx = min(len(recs) - 1, max(0, round((9.5 - overall) / 1.8)))
        out = EvaluatorOutput(
            dimensions=assessments,
            principal_strengths=[f"Strength {i + 1}" for i in range(5)],
            principal_weaknesses=[f"Weakness {i + 1}" for i in range(5)],
            critical_assumptions=["Assumes the described resources are available."],
            most_important_improvement="Add validation evidence for the central claim.",
            recommendation=recs[idx],
            recommendation_justification="Based on the weighted view of the dimension scores.",
            confidence="medium",
            confidence_reason="Evidence is partly demonstrated and partly prospective.",
            self_reported_overall_score=round(overall, 2),
        )
        return LLMResponse(
            text=out.model_dump_json(), stop_reason="stop", input_tokens=1000, output_tokens=900,
            resolved_model=f"fake:{self.cfg.model}", endpoint="fake://local", latency_s=0.0,
        )

    # ------------------------------------------------------------------ chair
    def _chair(self, req: LLMRequest) -> LLMResponse:
        m = req.meta
        self.chair_calls += 1
        labels: dict[str, dict] = m["labels"]  # label -> {overall, scores, recommendation}
        recs: list[str] = m["recommendations"]
        dims: list[str] = m["dimension_ids"]
        disagreements, minority = [], []
        for d in dims:
            vals = {lab: v["scores"][d] for lab, v in labels.items()}
            if max(vals.values()) - min(vals.values()) >= 2:
                low = min(vals, key=vals.get)
                disagreements.append(
                    Disagreement(
                        dimension_id=d,
                        summary=f"Scores range from {min(vals.values())} to {max(vals.values())}.",
                        evidence_assessment="indirectly_supported",
                        better_supported_position=low,
                        resolved=False,
                    )
                )
        overall = {lab: v["overall"] for lab, v in labels.items()}
        mean = sum(overall.values()) / len(overall)
        lowest = min(overall, key=overall.get)
        if abs(overall[lowest] - mean) / mean >= 0.10:
            minority.append(
                MinorityView(evaluator_label=lowest, dimension_id=dims[3 % len(dims)],
                             position="Considerably lower overall assessment.",
                             chair_assessment="Reasoning is partly evidence-based; retained as a minority view.")
            )
        omitted = []
        if self.opt.get("chair_flags_omission") and self.chair_calls == 1:
            omitted.append(OmittedEvidence(evaluator_label=lowest, dimension_id=dims[0],
                                           description="Evidence in section 1 was not considered."))
        idx = min(len(recs) - 1, max(0, round((9.5 - mean) / 1.8)))
        out = ChairOutput(
            information_package_summary="Synthetic summary produced by the fake Chair.",
            strong_agreement=[d for d in dims if all(abs(v["scores"][d] - labels[next(iter(labels))]["scores"][d]) <= 1 for v in labels.values())][:3],
            moderate_agreement=[],
            disagreements=disagreements,
            shared_assumptions=["Resources are available as described."],
            divergent_assumptions=[],
            unsupported_assumptions=[],
            bias_screen=["No systematic optimism or conservatism bias detected (fake)."],
            minority_views=minority,
            omitted_evidence=omitted,
            residual_risks=["Prospective claims remain unvalidated."],
            final_recommendation=recs[idx],
            justification="Recommendation follows the convergent evidence-based assessment.",
        )
        return LLMResponse(text=out.model_dump_json(), stop_reason="stop", input_tokens=5000,
                           output_tokens=1200, resolved_model=f"fake:{self.cfg.model}", endpoint="fake://local",
                           latency_s=0.0)


def dumps(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True)
