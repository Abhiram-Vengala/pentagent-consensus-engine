"""Optional model suggestions, with a simulated model. No network."""
from __future__ import annotations

import json

import casi_fixtures as fx
import httpx
from casi_helpers import app, application, upload
from test_mappings_api import renamed_draft


def model(seen: list, invented: bool = False):
    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        data = json.loads(body["messages"][1]["content"])
        mine = next(h for h in data["headings"] if h["title"] == "Our method of work")
        index = 99999 if invented else mine["draft_block_index"]
        answer = {"suggestions": [{"template_section": "1.2", "draft_block_index": index, "confidence": 0.8,
                                   "explanation": "both are about method"}]}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}],
                                         "usage": {"prompt_tokens": 200, "completion_tokens": 40}})
    return httpx.MockTransport(handle)


def draft() -> bytes:
    import io
    from docx import Document
    d = Document(io.BytesIO(renamed_draft()))
    next(p for p in d.paragraphs if p.text == "How we will work").text = "Our method of work"
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def setup(client, seen, **kwargs):
    client.app.state.casi.semantic_transport = model(seen, **kwargs)
    pid = application(client)
    upload(client, pid, draft())
    return pid


ASK = {"semantic_profile": "mesh-basic", "confirm_public": True}


def test_off_by_default_and_without_confirmation(tmp_path, monkeypatch):
    monkeypatch.setenv("MESH_API_KEY", "k")
    monkeypatch.delenv("CASI_SEMANTIC_MATCH", raising=False)
    seen: list = []
    with app(tmp_path) as client:
        pid = setup(client, seen)
        report = client.post(f"/api/proposals/{pid}/check", json=ASK).json()
        assert report["semantic"] == {"enabled": False, "status": "off", "suggestions": []}
        monkeypatch.setenv("CASI_SEMANTIC_MATCH", "1")
        for body in (None, {"semantic_profile": "mesh-basic"}, {"confirm_public": True}):
            assert client.post(f"/api/proposals/{pid}/check", json=body).json()["semantic"]["status"] == "off"
        fake = client.post(f"/api/proposals/{pid}/check",
                           json={"semantic_profile": "fake", "confirm_public": True}).json()
        assert "live development profile" in fake["semantic"]["status"]
    assert seen == []


def test_titles_only_suggestion_needs_review_and_is_cached(tmp_path, monkeypatch):
    monkeypatch.setenv("MESH_API_KEY", "k")
    monkeypatch.setenv("CASI_SEMANTIC_MATCH", "1")
    seen: list = []
    with app(tmp_path) as client:
        pid = setup(client, seen)
        report = client.post(f"/api/proposals/{pid}/check", json=ASK).json()
        assert "temperature" not in seen[0] and seen[0]["max_tokens"] == 2000
        sent = seen[0]["messages"][1]["content"]
        assert "fictional team" not in sent and "Describe" not in sent  # no body text, no instructions
        item = next(i for i in report["issues"] if i["code"] == "SEMANTIC_SUGGESTION")
        assert item["status"] == "needs_review" and item["template_ref"] == "1.2"
        assert not next(s for s in report["sections"] if s["number"] == "1.2")["matched"]  # never auto-accepted
        again = client.post(f"/api/proposals/{pid}/check", json=ASK).json()
        assert len(seen) == 1 and again["semantic"]["status"] == "answered from the cache"


def test_invented_heading_numbers_are_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("MESH_API_KEY", "k")
    monkeypatch.setenv("CASI_SEMANTIC_MATCH", "1")
    seen: list = []
    with app(tmp_path) as client:
        pid = setup(client, seen, invented=True)
        report = client.post(f"/api/proposals/{pid}/check", json=ASK).json()
        assert seen and report["semantic"]["suggestions"] == []


def test_a_broken_answer_is_not_an_error_for_the_user(tmp_path, monkeypatch):
    monkeypatch.setenv("MESH_API_KEY", "k")
    monkeypatch.setenv("CASI_SEMANTIC_MATCH", "1")
    with app(tmp_path) as client:
        client.app.state.casi.semantic_transport = httpx.MockTransport(
            lambda request: httpx.Response(200, json={"choices": [{"message": {"content": "not json"}}]}))
        pid = application(client)
        upload(client, pid, draft())
        response = client.post(f"/api/proposals/{pid}/check", json=ASK)
        assert response.status_code == 201 and "failed" in response.json()["semantic"]["status"]
