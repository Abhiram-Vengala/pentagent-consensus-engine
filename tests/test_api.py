"""API tests: TestClient, temporary database and runs folder, fake profile only."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# the repo root, so that plain "pytest -q" can import the api package
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api import db, engine  # noqa: E402
from api.main import create_app  # noqa: E402
from api.service import Settings  # noqa: E402

SELECTION = {"call_id": "sample-ria-2026", "topic_id": "sample-ria-topic-1",
             "destination_id": "sample-ria-dest-1"}
SAMPLE = "synthetic_horizon_ria_01"


@pytest.fixture()
def settings(tmp_path):
    base = Settings.from_env()
    base.db_path = tmp_path / "casi.db"
    base.runs_dir = tmp_path / "runs"
    base.demo_dir = tmp_path / "demo_runs"
    return base


@pytest.fixture()
def client(settings):
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def create(client, **extra):
    body = {"title": "AgriSense-X", **SELECTION, "sample_id": SAMPLE, **extra}
    response = client.post("/api/proposals", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def wait(client, run_id):
    for _ in range(600):
        status = client.get(f"/api/runs/{run_id}").json()
        if status["status"] not in ("QUEUED", "RUNNING"):
            return status
        time.sleep(0.1)
    raise AssertionError("run did not finish in 60 s")


def run(client, version_id, **body):
    response = client.post(f"/api/versions/{version_id}/runs", json={"profile": "fake", **body})
    assert response.status_code == 202, response.text
    return wait(client, response.json()["run_id"])


def new_version(client, proposal_id, suffix=" An added synthetic sentence."):
    current = client.get(f"/api/proposals/{proposal_id}").json()["versions"][-1]
    sections = [dict(s) for s in current["sections"]]
    sections[0]["text"] += suffix
    return client.post(f"/api/proposals/{proposal_id}/versions", json={"sections": sections})


def test_health_and_catalogue(client):
    assert client.get("/api/health").json() == {"ok": True}
    data = client.get("/api/catalogue").json()
    assert data["label"].startswith("Sample catalogue")
    available = [c for c in data["calls"] if c["status"] == "available"]
    assert len(available) == 2
    horizon = available[0]["framework"]
    assert horizon["protocol_id"] == "horizon-ria-v1.0"
    assert len(horizon["criteria"]) == 3
    assert horizon["provenance"]["status"] == "unverified_draft"


def test_samples_and_check(client):
    assert SAMPLE in [s["sample_id"] for s in client.get("/api/samples").json()]
    report = client.post("/api/packages/check", json={"sample_id": SAMPLE}).json()
    assert report["sha256"] and report["ok"]


def test_create_run_and_result(client):
    created = create(client)
    status = run(client, created["version_id"])
    assert status["status"] == "VALID", status
    assert len(status["evaluators"]) == 5
    assert any(e["type"] == "state" for e in status["events"])

    result = client.get(f"/api/runs/{status['run_id']}/result").json()
    assert len(result["criteria"]) == 3
    for criterion in result["criteria"]:
        assert criterion["status"] in ("meets", "below", "split"), criterion
        assert len(criterion["scores"]) == 5
    assert result["indicative"]["total_median"] is not None
    assert all(c["justification"] for e in result["evaluators"] for c in e["criteria"])

    assert "<" in client.get(f"/api/runs/{status['run_id']}/report").text
    assert client.get(f"/api/runs/{status['run_id']}/verify").json() == {
        "intact": True, "problems": []}


def test_disagree_scenario_forces_review(client):
    status = run(client, create(client)["version_id"], scenario="disagree")
    assert status["status"] == "VALID", status
    assert any(e["type"] == "rereview" for e in status["events"])


def test_new_version_compare_and_no_change(client):
    created = create(client)
    first = run(client, created["version_id"])
    proposal_id = created["proposal_id"]

    same = client.get(f"/api/proposals/{proposal_id}").json()["versions"][0]["sections"]
    refused = client.post(f"/api/proposals/{proposal_id}/versions", json={"sections": same})
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "no_change"

    response = new_version(client, proposal_id)
    assert response.status_code == 201, response.text
    assert response.json()["version"] == 2
    second = run(client, response.json()["version_id"])

    data = client.get("/api/compare", params={"a": first["run_id"], "b": second["run_id"]}).json()
    assert len(data["criteria"]) == 3
    assert all(c["delta"] is not None for c in data["criteria"])
    assert data["total_delta"] is not None

    itself = client.get("/api/compare", params={"a": first["run_id"], "b": first["run_id"]}).json()
    assert itself["total_delta"] == 0
    assert all(c["delta"] == 0 for c in itself["criteria"])
    assert all(e["delta"] == 0 for c in itself["criteria"] for e in c["by_evaluator"])


@pytest.mark.parametrize("change, code", [
    ({"call_id": "nope"}, "unknown_call"),
    ({"call_id": "sample-ia-2026"}, "call_not_available"),
    ({"topic_id": "nope"}, "unknown_topic"),
    ({"destination_id": "nope"}, "unknown_destination"),
])
def test_invalid_catalogue_ids_refused(client, change, code):
    response = client.post("/api/proposals", json={
        "title": "x", **SELECTION, "sample_id": SAMPLE, **change})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == code


def test_error_shape_and_missing_keys(client, monkeypatch):
    assert client.get("/api/runs/run_missing").json()["error"]["code"] == "not_found"
    assert client.post("/api/proposals", json={}).json()["error"]["code"] == "invalid_request"
    for name in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.setenv(name, "")
    version = create(client)["version_id"]
    response = client.post(f"/api/versions/{version}/runs", json={"profile": "dev-free"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "missing_api_key"


def test_replay_reproduces_result(client):
    created = create(client)
    original = run(client, created["version_id"])
    sources = client.get(f"/api/versions/{created['version_id']}/replay-sources").json()
    assert sources and sources[0]["source_run_id"] == original["run_id"]
    replayed = run(client, created["version_id"], profile="replay")
    assert replayed["status"] == "VALID", replayed
    a = client.get(f"/api/runs/{original['run_id']}/result").json()
    b = client.get(f"/api/runs/{replayed['run_id']}/result").json()
    assert [c["scores"] for c in a["criteria"]] == [c["scores"] for c in b["criteria"]]
    assert client.get(f"/api/runs/{replayed['run_id']}/verify").json()["intact"]


def test_demo_pack_missing_is_clear(client):
    response = client.post("/api/demo/load")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "demo_pack_missing"


def test_restart_marks_stale_runs_failed(settings):
    with TestClient(create_app(settings)) as first:
        created = create(first)
        with db.connect(settings.db_path) as con:
            con.execute(
                "INSERT INTO runs (id, version_id, protocol_id, protocol_sha256, profile, status, "
                "run_dir, started_at) VALUES ('run_stale', ?, 'horizon-ria-v1.0', 'x', 'fake', "
                "'RUNNING', ?, ?)",
                (created["version_id"], str(settings.runs_dir / "run_stale"), db.now()))
    with TestClient(create_app(settings)) as second:
        status = second.get("/api/runs/run_stale").json()
        assert status["status"] == "FAILED"
        assert status["error"] == "server restarted"
        assert second.get("/api/proposals").json()[0]["id"] == created["proposal_id"]


def test_bad_package_refused(client):
    sections = [{"id": "B-1", "title": "a", "text": "Synthetic text."},
                {"id": "B-1", "title": "b", "text": "Other synthetic text."}]
    assert client.post("/api/packages/check", json={"sections": sections}).json()["ok"] is False
    response = client.post("/api/proposals", json={"title": "x", **SELECTION, "sections": sections})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "package_invalid"


@pytest.mark.parametrize("scenario", ["agree", "disagree", "omission"])
def test_grant_framework_scenarios(client, scenario):
    created = create(client, call_id="sample-research-grant", topic_id="sample-grant-topic-1",
                     destination_id="sample-grant-dest-1", sample_id="synthetic_grant_01")
    status = run(client, created["version_id"], scenario=scenario)
    assert status["status"] == "VALID", status
    if scenario != "agree":
        assert any(e["type"] == "rereview" for e in status["events"])
    assert len(client.get(f"/api/runs/{status['run_id']}/result").json()["criteria"]) == 12


def test_invalid_run_has_no_recommendation_or_total(client, monkeypatch):
    original = engine.load_profile
    monkeypatch.setattr(engine, "load_profile", lambda name: engine.set_evaluator_options(
        original(name), "LLM3", {"fail_mode": "always_fail"}))
    status = run(client, create(client)["version_id"])
    assert status["status"] == "INVALID", status
    result = client.get(f"/api/runs/{status['run_id']}/result").json()
    assert result["invalid_reasons"]
    assert result["final_recommendation"] is None
    assert result["indicative"]["total_median"] is None


def test_replay_ignores_rate_limits():
    profile = engine.without_limits(engine.load_profile("dev-free"))
    assert all(e.rpm is None and e.tpm is None for e in profile.evaluators)
    assert profile.backoff_base_s == 0
