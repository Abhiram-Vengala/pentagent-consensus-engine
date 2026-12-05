"""Run state machine:

CREATED -> PACKAGE_FROZEN -> EVALUATING -> (VALIDATING inside each call) -> METRICS -> TRIGGER_CHECK
        -> [REREVIEW, max cycles] -> DELIBERATING -> [REREVIEW on Chair-flagged omission] -> REPORTING -> SEALED
INVALID is reachable from any stage (missing evaluator, package/protocol mismatch, ...).

Original evaluations are never overwritten; a review cycle writes new evaluation files (round N).
Scores in the final result come only from evaluations. The Chair cannot change them.
"""
from __future__ import annotations

import asyncio
import json
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from pentagent.agents.manager import AgentManager
from pentagent.audit.store import RunStore
from pentagent.config import Profile
from pentagent.consensus.engine import compute_metrics
from pentagent.prompts import prompt_files, prompt_hashes
from pentagent.protocol import Protocol
from pentagent.providers.base import LLMProvider
from pentagent.reports.render import render_html, render_markdown
from pentagent.schemas import ConsensusResult, Evaluation, InformationPackage


@dataclass
class RunResult:
    run_id: str
    run_dir: Path
    consensus: ConsensusResult
    evaluations: dict[str, Evaluation]


def new_run_id() -> str:
    return "run_" + secrets.token_hex(5)


async def run_pipeline(
    package: InformationPackage,
    protocol: Protocol,
    profile: Profile,
    runs_root: Path,
    *,
    run_id: str | None = None,
    shuffle_seed: int | None = None,
    providers: dict[str, LLMProvider] | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> RunResult:
    run_id = run_id or new_run_id()
    shuffle_seed = shuffle_seed if shuffle_seed is not None else secrets.randbelow(2**31)
    store = RunStore(runs_root, run_id)
    store.event("created", run_id=run_id, profile=profile.profile, is_development=profile.is_development)

    # ---- PACKAGE_FROZEN: everything that determines the result is hashed and stored first
    store.write("inputs/package.json", package.model_dump(mode="json"))
    store.write("inputs/protocol.json", protocol.model_dump(mode="json"))
    store.write("inputs/profile.json", profile.model_dump(mode="json"))
    for name, text in prompt_files(protocol).items():
        store.write(f"inputs/prompts/{name}", text)
    store.write("inputs/run_config.json", {"shuffle_seed": shuffle_seed, "run_id": run_id})
    pkg_sha = package.sha256()
    store.event("frozen", package_sha256=pkg_sha, protocol_sha256=protocol.sha256(),
                prompt_sha256=prompt_hashes(protocol), shuffle_seed=shuffle_seed)

    mgr = AgentManager(profile, protocol, package, store, run_id, providers, sleep)
    all_ids = [e.id for e in profile.evaluators]
    latest: dict[str, Evaluation] = {}
    cycle = 0

    def metrics_now() -> ConsensusResult:
        return compute_metrics(
            list(latest.values()), protocol, run_id=run_id, profile=profile.profile,
            is_development=profile.is_development, package_sha256=pkg_sha, rounds_used=cycle + 1,
        )

    def finish_invalid(reasons: list[str]) -> RunResult:
        res = ConsensusResult(
            consensus_id=f"cons_{run_id}", run_id=run_id, status="INVALID", invalid_reasons=reasons,
            profile=profile.profile, is_development=profile.is_development,
            protocol_id=protocol.protocol_id, package_sha256=pkg_sha, rounds_used=cycle + 1,
        )
        store.event("invalid", reasons=reasons)
        return _finish(store, res, latest, protocol, package)

    # ---- EVALUATING (round 1)
    store.event("state", state="EVALUATING")
    first = await mgr.run_round(all_ids, round_=1)
    if first.failures:
        return finish_invalid([f"{e}: {'; '.join(m)[:300]}" for e, m in first.failures.items()])
    latest.update(first.evaluations)

    # ---- METRICS / TRIGGER_CHECK / REREVIEW loop (statistical triggers T1-T3)
    metrics = metrics_now()
    while metrics.status == "VALID" and metrics.triggers and cycle < protocol.triggers.max_review_cycles:
        targets = sorted({e for t in metrics.triggers for e in t.evaluators})
        cycle += 1
        store.event("rereview", cycle=cycle, triggers=[t.model_dump() for t in metrics.triggers], targets=targets)
        out = await mgr.run_round(targets, round_=cycle + 1)
        if out.failures:
            return finish_invalid([f"{e}: re-review failed: {'; '.join(m)[:300]}" for e, m in out.failures.items()])
        latest.update(out.evaluations)
        metrics = metrics_now()
    if metrics.status == "INVALID":
        return finish_invalid(metrics.invalid_reasons)

    # ---- DELIBERATING
    store.event("state", state="DELIBERATING")
    chair, label_map, errs = await mgr.run_chair(latest, metrics, shuffle_seed)
    if chair is None:
        return finish_invalid([f"Chair failed: {'; '.join(errs)[:300]}"])

    # ---- Trigger 4: Chair-flagged omitted evidence -> targeted independent re-evaluation
    if chair.omitted_evidence and cycle < protocol.triggers.max_review_cycles:
        notes: dict[str, list[str]] = {}
        for o in chair.omitted_evidence:
            notes.setdefault(label_map[o.evaluator_label], []).append(f"[{o.dimension_id}] {o.description}")
        cycle += 1
        store.event("rereview", cycle=cycle, trigger="T4", targets=sorted(notes))
        review_notes = {
            eid: "Evidence in the Information Package that may have been overlooked in your previous "
                 "evaluation (reconsider independently; do not assume a particular score): " + " ".join(items)
            for eid, items in notes.items()
        }
        out = await mgr.run_round(sorted(notes), round_=cycle + 1, notes=review_notes)
        if out.failures:
            return finish_invalid([f"{e}: T4 re-review failed: {'; '.join(m)[:300]}" for e, m in out.failures.items()])
        latest.update(out.evaluations)
        metrics = metrics_now()
        if metrics.status == "INVALID":
            return finish_invalid(metrics.invalid_reasons)
        chair, label_map, errs = await mgr.run_chair(latest, metrics, shuffle_seed + cycle)
        if chair is None:
            return finish_invalid([f"Chair failed after re-review: {'; '.join(errs)[:300]}"])

    metrics.chair = chair
    metrics.label_map = label_map
    metrics.final_recommendation = chair.final_recommendation
    if metrics.triggers:
        metrics.notes.append(
            "Statistical triggers remain after the maximum review cycles; consensus is reported with Low "
            "confidence where applicable and a second evaluation is recommended before consequential decisions."
        )
    if chair.omitted_evidence and cycle >= protocol.triggers.max_review_cycles:
        metrics.notes.append("Chair still reports omitted evidence; review-cycle cap reached.")
    if protocol.provenance and protocol.provenance.get("status") != "verified":
        metrics.notes.append(
            f"FRAMEWORK NOT VERIFIED (status: {protocol.provenance.get('status', 'unknown')}): thresholds, weights "
            "and assessment aspects must be checked against the call's official documents before the results are used."
        )
    if profile.is_development:
        metrics.notes.append("DEVELOPMENT RUN: free-tier/fake models. NOT valid for protocol validation (SC1-SC7).")
    return _finish(store, metrics, latest, protocol, package)


def _finish(
    store: RunStore, res: ConsensusResult, latest: dict[str, Evaluation], protocol: Protocol,
    package: InformationPackage,
) -> RunResult:
    store.event("state", state="REPORTING")
    store.write("consensus/consensus.json", res.model_dump(mode="json"))
    store.write_or_replace("report/report.md", render_markdown(res, latest, protocol, package))
    store.write_or_replace("report/report.html", render_html(res, latest, protocol, package))
    store.event("state", state="SEALED", status=res.status)
    manifest = store.seal()
    store.run_manifest = manifest  # type: ignore[attr-defined]
    return RunResult(run_id=store.run_id, run_dir=store.dir, consensus=res, evaluations=latest)


def load_run_inputs(run_dir: Path) -> tuple[InformationPackage, Protocol, dict]:
    run_dir = Path(run_dir)
    pkg = InformationPackage.model_validate(json.loads((run_dir / "inputs/package.json").read_text(encoding="utf-8")))
    proto = Protocol.model_validate(json.loads((run_dir / "inputs/protocol.json").read_text(encoding="utf-8")))
    cfg = json.loads((run_dir / "inputs/run_config.json").read_text(encoding="utf-8"))
    return pkg, proto, cfg
