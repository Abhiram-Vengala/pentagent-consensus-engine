"""One structured LLM call with the full retry / repair / audit policy.

Policy (RFC 6.3.6 incident handling):
* provider errors marked retryable -> exponential backoff, up to profile.max_provider_retries
* refusal / auth / non-retryable -> fail immediately
* invalid or truncated output -> up to profile.max_repairs repair attempts. A repair re-sends the
  ORIGINAL request plus a note about THIS evaluator's own validation errors. Nothing from any other
  evaluator can enter a retry.
Every attempt is recorded in calls/ whether it succeeded or not.
"""
from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from pentagent.audit.store import RunStore
from pentagent.config import EvaluatorConfig, Profile
from pentagent.prompts import Prompt
from pentagent.providers.base import LLMProvider, LLMRequest, ProviderError, estimate_tokens
from pentagent.providers.ratelimit import RateLimiter
from pentagent.providers.replay import request_key
from pentagent.schemas import CallRecord

T = TypeVar("T", bound=BaseModel)
TRUNCATED = {"length", "max_tokens", "MAX_TOKENS"}


@dataclass
class CallResult:
    parsed: BaseModel | None
    errors: list[str] = field(default_factory=list)
    attempts: int = 0
    records: list[CallRecord] = field(default_factory=list)


async def structured_call(
    *,
    store: RunStore,
    profile: Profile,
    cfg: EvaluatorConfig,
    provider: LLMProvider,
    limiter: RateLimiter,
    prompt: Prompt,
    model_cls: type[T],
    validate: Callable[[T], list[str]],
    kind: str,
    round_: int,
    meta: dict[str, Any],
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> CallResult:
    result = CallResult(parsed=None)
    provider_retries = repairs = 0
    repair_note = ""
    store.write_or_replace(f"prompts_used/{prompt.fingerprint()[:16]}.json",
                           {"fingerprint": prompt.fingerprint(), "system": prompt.system, "user": prompt.user,
                            "schema_name": prompt.schema_name})
    while True:
        result.attempts += 1
        user = prompt.user + repair_note
        req = LLMRequest(system=prompt.system, user=user, schema_name=prompt.schema_name,
                         schema=prompt.schema, max_tokens=cfg.max_tokens, temperature=cfg.temperature,
                         seed=cfg.seed, meta=dict(meta))
        rec = CallRecord(
            seq=store.next_call_seq(), evaluator_id=cfg.id, kind=kind, round=round_, attempt=result.attempts,
            provider=cfg.provider, requested_model=cfg.model, temperature=cfg.temperature, seed=cfg.seed,
            request_fingerprint=prompt.fingerprint(),
        )
        raw: dict | None = None
        err_kind = None
        retryable = False
        t0 = time.monotonic()
        try:
            await limiter.acquire(estimate_tokens(req.system + req.user))
            resp = await provider.complete(req)
            rec.resolved_model, rec.endpoint = resp.resolved_model, resp.endpoint
            rec.stop_reason = resp.stop_reason
            rec.input_tokens, rec.output_tokens = resp.input_tokens, resp.output_tokens
            rec.latency_s = resp.latency_s if resp.latency_s is not None else time.monotonic() - t0
            raw = resp.__dict__
        except ProviderError as e:
            err_kind, retryable = e.kind, e.retryable
            rec.error, rec.outcome = str(e), "refused" if e.kind == "refusal" else "provider_error"
        except ValueError as e:  # client-side limiter refusal (request larger than provider limit)
            err_kind = "client_limit"
            rec.error, rec.outcome = str(e), "provider_error"

        errors: list[str] = []
        parsed = None
        if raw is not None:
            if rec.stop_reason in TRUNCATED:
                rec.outcome = "truncated"
                errors = ["output truncated (hit max_tokens); respond more concisely"]
            else:
                try:
                    parsed = model_cls.model_validate_json(raw["text"])
                    errors = validate(parsed)
                except (ValidationError, ValueError) as e:
                    errors = [f"output is not valid against the schema: {str(e)[:400]}"]
                    parsed = None
                if errors:
                    rec.outcome = "invalid_output"
                    rec.error = "; ".join(errors)[:500]
        _write_call(store, rec, req, raw, err_kind, retryable, meta)
        result.records.append(rec)
        store.event("call", evaluator=cfg.id, kind=kind, round=round_, attempt=rec.attempt, outcome=rec.outcome)

        if raw is not None and not errors:
            result.parsed = parsed
            return result

        if raw is None:  # provider-level failure
            if retryable and provider_retries < profile.max_provider_retries:
                provider_retries += 1
                await sleep(profile.backoff_base_s * (2 ** (provider_retries - 1)))
                continue
            result.errors = [rec.error or "provider failure"]
            return result

        if repairs < profile.max_repairs:
            repairs += 1
            repair_note = (
                "\n\nREPAIR REQUEST: your previous output was rejected for these reasons: "
                + " | ".join(errors[:8])
                + ". Return a corrected complete JSON object."
            )
            continue
        result.errors = errors
        return result


def _write_call(store: RunStore, rec: CallRecord, req: LLMRequest, raw: dict | None,
                err_kind: str | None, retryable: bool, meta: dict) -> None:
    store.write(
        f"calls/{rec.seq:04d}_{rec.evaluator_id}.json",
        {
            "seq": rec.seq,
            "meta": {"evaluator_id": rec.evaluator_id, "kind": rec.kind, "round": rec.round,
                     "attempt": rec.attempt},
            "request_key": request_key(req),
            "request_fingerprint": rec.request_fingerprint,
            "repair": req.user.count("REPAIR REQUEST") > 0,
            "response": raw,
            "error_kind": err_kind,
            "error": rec.error,
            "retryable": retryable,
            "record": json.loads(rec.model_dump_json()),
        },
    )
