"""Google Gemini (AI Studio) adapter using generateContent with a JSON Schema.

STATUS: written against the documented API; NOT yet exercised against the live endpoint (needs key).
Covered by request/response-shape tests using httpx.MockTransport.
"""
from __future__ import annotations

import os
import time

import httpx

from pentagent.config import EvaluatorConfig
from pentagent.providers.base import LLMProvider, LLMRequest, LLMResponse, ProviderError

BASE = "https://generativelanguage.googleapis.com/v1beta"


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, cfg: EvaluatorConfig, transport: httpx.AsyncBaseTransport | None = None):
        self.cfg = cfg
        self._transport = transport
        self._key = os.environ.get(cfg.api_key_env or "", "")

    def _body(self, req: LLMRequest) -> dict:
        gen: dict = {
            "responseMimeType": "application/json",
            "responseJsonSchema": req.schema,
            "maxOutputTokens": req.max_tokens,
        }
        if req.temperature is not None:
            gen["temperature"] = req.temperature
        if req.seed is not None:
            gen["seed"] = req.seed
        return {
            "systemInstruction": {"parts": [{"text": req.system}]},
            "contents": [{"role": "user", "parts": [{"text": req.user}]}],
            "generationConfig": gen,
        }

    async def complete(self, req: LLMRequest) -> LLMResponse:
        if not self._key and self._transport is None:
            raise ProviderError("auth", f"env var {self.cfg.api_key_env} is not set", retryable=False)
        url = f"{BASE}/models/{self.cfg.model}:generateContent"
        t0 = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=self.cfg.timeout_s, transport=self._transport) as c:
                r = await c.post(url, json=self._body(req), headers={"x-goog-api-key": self._key})
        except httpx.TimeoutException as e:
            raise ProviderError("timeout", str(e), retryable=True) from e
        except httpx.HTTPError as e:
            raise ProviderError("http", str(e), retryable=True) from e
        if r.status_code == 429:
            raise ProviderError("rate_limit", r.text[:300], retryable=True)
        if r.status_code in (401, 403):
            raise ProviderError("auth", r.text[:300], retryable=False)
        if r.status_code >= 500:
            raise ProviderError("http", f"{r.status_code} {r.text[:300]}", retryable=True)
        if r.status_code >= 400:
            raise ProviderError("http", f"{r.status_code} {r.text[:300]}", retryable=False)
        try:
            data = r.json()
        except Exception as e:  # noqa: BLE001
            raise ProviderError("bad_response", r.text[:200]) from e
        if (data.get("promptFeedback") or {}).get("blockReason"):
            raise ProviderError("refusal", str(data["promptFeedback"])[:300])
        cands = data.get("candidates") or []
        if not cands:
            raise ProviderError("bad_response", f"no candidates: {str(data)[:200]}")
        cand = cands[0]
        parts = (cand.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        usage = data.get("usageMetadata") or {}
        return LLMResponse(
            text=text,
            stop_reason=cand.get("finishReason"),
            input_tokens=usage.get("promptTokenCount"),
            output_tokens=usage.get("candidatesTokenCount"),
            resolved_model=data.get("modelVersion") or self.cfg.model,
            endpoint=url,
            latency_s=time.monotonic() - t0,
        )
