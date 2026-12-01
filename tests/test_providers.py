import json

import httpx
import pytest

from pentagent.config import EvaluatorConfig
from pentagent.providers.base import LLMRequest, ProviderError
from pentagent.providers.gemini import GeminiProvider
from pentagent.providers.openai_compat import OpenAICompatProvider
from pentagent.providers.ratelimit import RateLimiter

REQ = LLMRequest(system="sys", user="usr", schema_name="X", schema={"type": "object"}, max_tokens=100,
                 temperature=0.2, seed=7)


def cfg(**kw):
    base = dict(id="LLM2", provider="openai_compat", model="m", api_key_env="K", options={"vendor": "groq"})
    base.update(kw)
    return EvaluatorConfig(**base)


def transport(handler):
    return httpx.MockTransport(handler)


async def test_openai_compat_request_and_response_shape():
    seen = {}

    def h(request):
        seen["url"], seen["body"], seen["auth"] = str(request.url), json.loads(request.content), request.headers["authorization"]
        return httpx.Response(200, json={"model": "m-0613", "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": 5, "completion_tokens": 3}})

    p = OpenAICompatProvider(cfg(), transport(h)); p._key = "secret"
    r = await p.complete(REQ)
    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen["auth"] == "Bearer secret"
    rf = seen["body"]["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True and rf["json_schema"]["name"] == "X"
    assert seen["body"]["temperature"] == 0.2 and seen["body"]["seed"] == 7
    assert r.resolved_model == "m-0613" and r.input_tokens == 5 and r.stop_reason == "stop"


async def test_temperature_omitted_when_none():
    seen = {}

    def h(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]})

    p = OpenAICompatProvider(cfg(), transport(h)); p._key = "k"
    await p.complete(LLMRequest("s", "u", "X", {"type": "object"}))
    assert "temperature" not in seen["body"] and "seed" not in seen["body"]


async def test_json_mode_only_variant():
    seen = {}

    def h(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]})

    p = OpenAICompatProvider(cfg(options={"vendor": "openrouter", "json_mode_only": True}), transport(h)); p._key = "k"
    await p.complete(REQ)
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert "JSON schema to follow" in seen["body"]["messages"][1]["content"]


@pytest.mark.parametrize("status,kind,retry", [(429, "rate_limit", True), (503, "http", True),
                                               (401, "auth", False), (400, "http", False)])
async def test_openai_compat_error_mapping(status, kind, retry):
    p = OpenAICompatProvider(cfg(), transport(lambda r: httpx.Response(status, text="x"))); p._key = "k"
    with pytest.raises(ProviderError) as e:
        await p.complete(REQ)
    assert (e.value.kind, e.value.retryable) == (kind, retry)


async def test_refusal_is_mapped():
    body = {"choices": [{"message": {"content": None, "refusal": "no"}, "finish_reason": "stop"}]}
    p = OpenAICompatProvider(cfg(), transport(lambda r: httpx.Response(200, json=body))); p._key = "k"
    with pytest.raises(ProviderError) as e:
        await p.complete(REQ)
    assert e.value.kind == "refusal"


async def test_missing_key_is_auth_error():
    p = OpenAICompatProvider(cfg(api_key_env="DEFINITELY_UNSET_KEY_XYZ"))
    with pytest.raises(ProviderError) as e:
        await p.complete(REQ)
    assert e.value.kind == "auth"


async def test_gemini_request_and_response_shape():
    seen = {}

    def h(request):
        seen["url"], seen["body"], seen["key"] = str(request.url), json.loads(request.content), request.headers["x-goog-api-key"]
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "{}"}]}, "finishReason": "STOP"}],
                                         "usageMetadata": {"promptTokenCount": 9, "candidatesTokenCount": 4},
                                         "modelVersion": "gemini-3.5-flash-001"})

    p = GeminiProvider(cfg(provider="gemini", model="gemini-3.5-flash", options={}), transport(h)); p._key = "g"
    r = await p.complete(REQ)
    assert seen["url"].endswith("/models/gemini-3.5-flash:generateContent") and seen["key"] == "g"
    g = seen["body"]["generationConfig"]
    assert g["responseMimeType"] == "application/json" and g["responseJsonSchema"] == {"type": "object"}
    assert g["temperature"] == 0.2 and g["seed"] == 7
    assert r.resolved_model == "gemini-3.5-flash-001" and r.output_tokens == 4


async def test_gemini_safety_block_is_refusal():
    p = GeminiProvider(cfg(provider="gemini", options={}),
                       transport(lambda r: httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}})))
    p._key = "g"
    with pytest.raises(ProviderError) as e:
        await p.complete(REQ)
    assert e.value.kind == "refusal"


async def test_ratelimiter_rejects_oversized_request():
    with pytest.raises(ValueError, match="provider limit"):
        await RateLimiter(rpm=30, tpm=8000).acquire(9000)


async def test_ratelimiter_blocks_over_rpm():
    import time
    rl = RateLimiter(rpm=2, tpm=None, window_s=0.3)
    t0 = time.monotonic()
    for _ in range(3):
        await rl.acquire(1)
    assert time.monotonic() - t0 >= 0.29
