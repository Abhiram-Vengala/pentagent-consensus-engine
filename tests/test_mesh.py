"""Mesh basic profile: profile registry, key and confirmation gates, request shape, cost.

MOCK-DATA TESTS ONLY. Nothing here talks to api.meshapi.ai; a pass does not show that the live
integration works. Use `python tools/mesh_check.py` with a real MESH_API_KEY for that.
"""
from __future__ import annotations

import asyncio
import json

import httpx
from casi_helpers import app, application, settings, upload  # noqa: F401
import casi_fixtures as fx

from api import engine
from api import profiles as registry
from pentagent.config import load_profile
from pentagent.providers.base import LLMRequest
from pentagent.providers.openai_compat import OpenAICompatProvider


def test_profile_list_shows_models_and_key_status_but_never_the_key(tmp_path, monkeypatch):
    monkeypatch.setenv("MESH_API_KEY", "secret-value-123")
    with app(tmp_path) as client:
        rows = {r["name"]: r for r in client.get("/api/profiles").json()}
    assert {"fake", "dev-free", "mesh-basic"} <= set(rows)
    mesh = rows["mesh-basic"]
    assert mesh["live"] and mesh["development"] and mesh["priced"] and mesh["missing_keys"] == []
    assert [m["id"] for m in mesh["models"]] == ["LLM1", "LLM2", "LLM3", "LLM4", "LLM5"]
    assert "secret-value-123" not in json.dumps(rows)
    assert rows["fake"]["live"] is False


def test_mesh_without_key_or_confirmation_is_refused(tmp_path, monkeypatch):
    monkeypatch.delenv("MESH_API_KEY", raising=False)
    monkeypatch.setattr(engine, "load_env", lambda: None)
    with app(tmp_path) as client:
        pid = application(client)
        upload(client, pid, fx.draft_docx())
        r = client.post(f"/api/proposals/{pid}/evaluate", json={"profile": "mesh-basic", "acknowledge": True})
        assert r.status_code == 409 and r.json()["error"]["code"] == "confirm_public_required"
        monkeypatch.setenv("MESH_API_KEY", "k")
        r = client.post(f"/api/proposals/{pid}/evaluate", json={"profile": "mesh-basic", "acknowledge": True})
        assert r.json()["error"]["code"] == "confirm_public_required"
        monkeypatch.delenv("MESH_API_KEY")
        r = client.post(f"/api/proposals/{pid}/evaluate",
                        json={"profile": "mesh-basic", "confirm_public": True, "acknowledge": True})
        assert r.status_code == 400 and r.json()["error"]["code"] == "missing_api_key"
        assert "MESH_API_KEY" in r.json()["error"]["message"]
        r = client.post(f"/api/proposals/{pid}/evaluate", json={"profile": "nope", "acknowledge": True})
        assert r.json()["error"]["code"] == "unknown_profile"


def test_dev_free_still_asks_for_its_own_keys(tmp_path, monkeypatch):
    for v in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(engine, "load_env", lambda: None)
    with app(tmp_path) as client:
        pid = application(client)
        upload(client, pid, fx.draft_docx())
        r = client.post(f"/api/proposals/{pid}/evaluate", json={"profile": "dev-free", "confirm_public": True,
                                                           "acknowledge": True})
        assert r.json()["error"]["code"] == "missing_api_key"


def _provider(model_index: int, seen: list):
    cfg = load_profile("mesh-basic").evaluators[model_index]

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        body = json.loads(request.content)
        return httpx.Response(200, json={"model": body["model"], "choices": [
            {"message": {"content": "{}"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 50}})
    return OpenAICompatProvider(cfg, transport=httpx.MockTransport(handler))


def _call(provider):
    req = LLMRequest(system="s", user="u", schema_name="x", schema={"type": "object"}, max_tokens=100)
    return asyncio.run(provider.complete(req))


def test_requests_go_to_mesh_with_bearer_key_and_the_right_response_format(monkeypatch):
    monkeypatch.setenv("MESH_API_KEY", "k-test")
    seen: list = []
    for i in range(5):
        _call(_provider(i, seen))
    assert all(str(r.url) == "https://api.meshapi.ai/v1/chat/completions" for r in seen)
    assert all(r.headers["authorization"] == "Bearer k-test" for r in seen)
    formats = [json.loads(r.content)["response_format"]["type"] for r in seen]
    assert formats == ["json_schema"] * 4 + ["json_object"]  # Haiku has no structured output
    assert json.loads(seen[4].content)["model"] == "anthropic/claude-haiku-5.5"


def test_cost_comes_from_call_tokens_and_saved_prices(tmp_path):
    profile = load_profile("mesh-basic").model_dump(mode="json")
    (tmp_path / "inputs").mkdir()
    (tmp_path / "calls").mkdir()
    (tmp_path / "inputs" / "profile.json").write_text(json.dumps(profile), encoding="utf-8")
    for i, e in enumerate(profile["evaluators"]):
        rec = {"record": {"requested_model": e["model"], "input_tokens": 60000, "output_tokens": 4000}}
        (tmp_path / "calls" / f"{i:04d}_{e['id']}.json").write_text(json.dumps(rec), encoding="utf-8")
    (tmp_path / "calls" / "9999_x.json").write_text(
        json.dumps({"record": {"requested_model": "unknown/model", "input_tokens": 5, "output_tokens": 5}}),
        encoding="utf-8")
    cost = registry.run_cost(tmp_path)
    expected = sum(60000 * e["options"]["price_in"] / 1e6 + 4000 * e["options"]["price_out"] / 1e6
                   for e in profile["evaluators"])
    assert abs(cost["usd"] - round(expected, 4)) < 1e-9
    assert cost["calls"] == 6 and cost["calls_without_cost"] == 1
    assert registry.run_cost(tmp_path / "nowhere") is None


def _mesh_transport(drop_model: str | None = None, bad_json: str | None = None):
    profile = load_profile("mesh-basic")
    models = [{"id": e.model, "pricing": {"prompt_usd_per_1m": e.options["price_in"],
                                          "completion_usd_per_1m": e.options["price_out"]}}
              for e in profile.evaluators if e.model != drop_model]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer k-test"
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": models})
        body = json.loads(request.content)
        text = "not json" if body["model"] == bad_json else '{"ok": true, "word": "tree"}'
        return httpx.Response(200, json={"model": body["model"], "usage": {"prompt_tokens": 40, "completion_tokens": 12},
                                         "choices": [{"message": {"content": text}}]})
    return httpx.MockTransport(handler)


def test_mesh_check_tool_reports_ok_and_problems(tmp_path, monkeypatch, capsys):
    import sys
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "tools"))
    import mesh_check
    monkeypatch.setenv("MESH_API_KEY", "k-test")
    report = tmp_path / "r.txt"
    assert mesh_check.main([], _mesh_transport(), report) == 0
    text = report.read_text("utf-8")
    assert "all checks passed" in text and "k-test" not in text and text.count("valid JSON") >= 5
    assert mesh_check.main([], _mesh_transport(drop_model="openai/gpt-6-luna"), report) == 1
    assert "not in the listing" in report.read_text("utf-8")
    assert mesh_check.main([], _mesh_transport(bad_json="z-ai/glm-5.3-flash"), report) == 1
    monkeypatch.delenv("MESH_API_KEY")
    monkeypatch.setattr(engine, "load_env", lambda: None)
    assert mesh_check.main([], None, report) == 2
