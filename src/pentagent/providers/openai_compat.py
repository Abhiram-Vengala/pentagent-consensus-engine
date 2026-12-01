"""OpenAI-compatible Chat Completions adapter (Groq, Mistral, OpenRouter, xAI, OpenAI).

STATUS: written against the documented API; NOT yet exercised against live endpoints (needs keys).
Covered by request/response-shape tests using httpx.MockTransport.
"""
from __future__ import annotations

import os
import time

import httpx

from pentagent.config import EvaluatorConfig
from pentagent.providers.base import LLMProvider, LLMRequest, LLMResponse, ProviderError

KNOWN_BASES = {
    "groq": "https://api.groq.com/openai/v1",
    "mistral": "https://api.mistral.ai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "openai": "https://api.openai.com/v1",
    "xai": "https://api.x.ai/v1",
}


class OpenAICompatProvider(LLMProvider):
    name = "openai_compat"

    def __init__(self, cfg: EvaluatorConfig, transport: httpx.AsyncBaseTransport | None = None):
        self.cfg = cfg
        vendor = cfg.options.get("vendor", "")
        self.base_url = (cfg.base_url or KNOWN_BASES.get(vendor, "")).rstrip("/")
        if not self.base_url:
            raise ValueError(f"{cfg.id}: set base_url or options.vendor ({', '.join(KNOWN_BASES)})")
        self.strict = bool(cfg.options.get("strict_schema", True))
        self.json_mode_only = bool(cfg.options.get("json_mode_only", False))
        self._transport = transport
        self._key = os.environ.get(cfg.api_key_env or "", "")

    def _body(self, req: LLMRequest) -> dict:
        body: dict = {
            "model": self.cfg.model,
            "messages": [
                {"role": "system", "content": req.system},
                {"role": "user", "content": req.user},
            ],
            "max_tokens": req.max_tokens,
        }
        if self.json_mode_only:
            body["response_format"] = {"type": "json_object"}
            body["messages"][1]["content"] += "\n\nJSON schema to follow:\n" + str(req.schema)
        else:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": req.schema_name, "strict": self.strict, "schema": req.schema},
            }
        if req.temperature is not None:
            body["temperature"] = req.temperature
        if req.seed is not None:
            body["seed"] = req.seed
        return body

    async def complete(self, req: LLMRequest) -> LLMResponse:
        if not self._key and self._transport is None:
            raise ProviderError("auth", f"env var {self.cfg.api_key_env} is not set", retryable=False)
        url = f"{self.base_url}/chat/completions"
        t0 = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=self.cfg.timeout_s, transport=self._transport) as c:
                r = await c.post(url, json=self._body(req), headers={"Authorization": f"Bearer {self._key}"})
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
            choice = data["choices"][0]
            msg = choice["message"]
        except Exception as e:  # noqa: BLE001
            raise ProviderError("bad_response", f"unparseable body: {r.text[:200]}", retryable=False) from e
        finish = choice.get("finish_reason")
        if msg.get("refusal"):
            raise ProviderError("refusal", str(msg["refusal"])[:300], retryable=False)
        usage = data.get("usage") or {}
        return LLMResponse(
            text=msg.get("content") or "",
            stop_reason=finish,
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            resolved_model=data.get("model"),
            endpoint=url,
            latency_s=time.monotonic() - t0,
        )
