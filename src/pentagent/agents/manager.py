"""Agent manager: runs evaluators in parallel in isolation, and the Chair deliberation."""
from __future__ import annotations

import asyncio
import random
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from pentagent.agents.caller import structured_call
from pentagent.audit.store import RunStore
from pentagent.config import Profile
from pentagent.consensus.engine import compute_metrics  # noqa: F401  (re-exported for convenience)
from pentagent.prompts import Prompt, build_chair_prompt, build_evaluator_prompt
from pentagent.protocol import Protocol
from pentagent.providers.base import LLMProvider
from pentagent.providers.factory import build_provider
from pentagent.providers.ratelimit import RateLimiter
from pentagent.schemas import (
    ChairOutput,
    ConsensusResult,
    Evaluation,
    EvaluatorOutput,
    InformationPackage,
)
from pentagent.validation.validators import reliability, validate_chair, validate_evaluation

_SENT = re.compile(r"(?<=[.!?])\s+")


def package_quotes(package: InformationPackage, limit: int = 60) -> list[tuple[str, str]]:
    """Verbatim sentences (section id, sentence); used by the fake provider only."""
    out = []
    for s in package.sections:
        for sent in _SENT.split(s.text.strip()):
            sent = sent.strip()
            if 30 <= len(sent) <= 220:
                out.append((sent, s.id))
    return out[:limit] or [(package.sections[0].text[:100], package.sections[0].id)]


@dataclass
class RoundOutcome:
    evaluations: dict[str, Evaluation] = field(default_factory=dict)
    failures: dict[str, list[str]] = field(default_factory=dict)


class AgentManager:
    def __init__(
        self,
        profile: Profile,
        protocol: Protocol,
        package: InformationPackage,
        store: RunStore,
        run_id: str,
        providers: dict[str, LLMProvider] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self.profile, self.protocol, self.package, self.store, self.run_id = profile, protocol, package, store, run_id
        self.sleep = sleep
        providers = providers or {}
        self.providers = {e.id: providers.get(e.id) or build_provider(e) for e in profile.model_configs()}
        self.limiters = {e.id: RateLimiter(e.rpm, e.tpm) for e in profile.model_configs()}
        self.pkg_sha = package.sha256()
        self._quotes = package_quotes(package)

    # ------------------------------------------------------------------ evaluators
    def _meta(self, eid: str, round_: int) -> dict:
        # Side channel for the FAKE provider only. Contains nothing about other evaluators.
        return {
            "kind": "evaluator", "evaluator_id": eid, "round": round_,
            "dimension_ids": self.protocol.dimension_ids,
            "dimension_names": {d.id: d.name for d in self.protocol.dimensions},
            "recommendations": self.protocol.recommendations,
            "quotes": self._quotes, "package_sha256": self.pkg_sha,
            **self._scale_meta(),
        }

    def _scale_meta(self) -> dict:
        p = self.protocol
        return {
            "scale": {"min": p.scale.min, "max": p.scale.max, "step": p.scale.step},
            "aggregation": p.scoring.aggregation,
            "thresholds": {d.id: d.threshold for d in p.dimensions if d.threshold is not None},
        }

    async def _one(self, eid: str, round_: int, prompt: Prompt) -> tuple[str, Evaluation | list[str]]:
        cfg = self.profile.evaluator(eid)
        captured = {}

        def validate(out: EvaluatorOutput) -> list[str]:
            v = validate_evaluation(out, self.protocol, self.package)
            captured["v"] = v
            return v.errors

        res = await structured_call(
            store=self.store, profile=self.profile, cfg=cfg, provider=self.providers[eid],
            limiter=self.limiters[eid], prompt=prompt, model_cls=EvaluatorOutput, validate=validate,
            kind="evaluator", round_=round_, meta=self._meta(eid, round_), sleep=self.sleep,
        )
        if res.parsed is None:
            return eid, res.errors or ["unknown failure"]
        v = captured["v"]
        last = res.records[-1]
        ev = Evaluation(
            evaluation_id=f"{self.run_id}:{eid}:r{round_}", evaluator_id=eid, provider=cfg.provider,
            model=last.resolved_model or cfg.model, round=round_, protocol_id=self.protocol.protocol_id,
            package_sha256=self.pkg_sha, output=res.parsed, overall_score=v.overall, scores=v.scores,
            ranking_score=v.ranking, warnings=v.warnings, verified_quotes=v.verified_quotes, total_quotes=v.total_quotes,
            reliability=reliability(v, len(self.protocol.dimension_ids)),
        )
        self.store.write(f"evaluations/{ev.evaluation_id.replace(':', '_')}.json", ev.model_dump(mode="json"))
        return eid, ev

    async def run_round(
        self, evaluator_ids: list[str], round_: int, notes: dict[str, str] | None = None
    ) -> RoundOutcome:
        """Evaluate in parallel. Each evaluator gets a request built only from the frozen package."""
        notes = notes or {}
        base = build_evaluator_prompt(self.protocol, self.package)
        prompts = {
            eid: (build_evaluator_prompt(self.protocol, self.package, notes[eid]) if eid in notes else base)
            for eid in evaluator_ids
        }
        self.store.event("round_start", round=round_, evaluators=evaluator_ids,
                         package_sha256=self.pkg_sha, base_fingerprint=base.fingerprint(),
                         fingerprints={e: p.fingerprint() for e, p in prompts.items()})
        results = await asyncio.gather(*(self._one(e, round_, prompts[e]) for e in evaluator_ids))
        out = RoundOutcome()
        for eid, r in results:
            if isinstance(r, Evaluation):
                out.evaluations[eid] = r
            else:
                out.failures[eid] = r
        self.store.event("round_end", round=round_, ok=sorted(out.evaluations), failed=sorted(out.failures))
        return out

    # ------------------------------------------------------------------ chair
    async def run_chair(
        self, evaluations: dict[str, Evaluation], metrics: ConsensusResult, shuffle_seed: int
    ) -> tuple[ChairOutput | None, dict[str, str], list[str]]:
        ids = sorted(evaluations)
        labels = list("ABCDE")
        order = ids[:]
        random.Random(shuffle_seed).shuffle(order)  # anonymised, shuffled (blueprint issue 6)
        label_map = {f"Evaluator {labels[i]}": eid for i, eid in enumerate(order)}
        labelled = [(lab, evaluations[eid]) for lab, eid in label_map.items()]
        prompt = build_chair_prompt(self.protocol, self.package, labelled, metrics)
        cfg = self.profile.evaluator(self.profile.chair)
        meta = {
            "kind": "chair", "evaluator_id": cfg.id, "recommendations": self.protocol.recommendations,
            "dimension_ids": self.protocol.dimension_ids, **self._scale_meta(),
            "labels": {lab: {"overall": ev.overall_score, "scores": ev.scores,
                             "recommendation": ev.output.recommendation} for lab, ev in labelled},
        }
        self.store.event("chair_start", label_map=label_map, shuffle_seed=shuffle_seed)
        res = await structured_call(
            store=self.store, profile=self.profile, cfg=cfg, provider=self.providers[cfg.id],
            limiter=self.limiters[cfg.id], prompt=prompt, model_cls=ChairOutput,
            validate=lambda o: validate_chair(o, self.protocol, list(label_map)),
            kind="chair", round_=0, meta=meta, sleep=self.sleep,
        )
        return res.parsed, label_map, res.errors  # type: ignore[return-value]
