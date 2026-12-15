"""Shared set-up for the CASI API tests: temporary storage, fake europa.eu, fake provider, no network."""
from __future__ import annotations

import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import casi_fixtures as fx  # noqa: E402

from api.main import create_app  # noqa: E402
from api.service import Settings  # noqa: E402


def settings(tmp_path: Path, **extra) -> Settings:
    base = Settings.from_env()
    base.db_path = tmp_path / "casi.db"
    base.runs_dir = tmp_path / "runs"
    base.demo_dir = tmp_path / "demo_runs"
    base.data_dir = tmp_path / "data"
    base.offline = False
    base.inline_jobs = True
    base.transport = fx.transport()
    for name, value in extra.items():
        setattr(base, name, value)
    return base


def app(tmp_path: Path, **extra) -> TestClient:
    return TestClient(create_app(settings(tmp_path, **extra)))


def ready_framework(client) -> dict:
    assert client.post("/api/resolve", json={"input": fx.TOPIC}).status_code == 200
    job = client.post("/api/rules-jobs", json={"topic_id": fx.TOPIC}).json()
    assert job["state"] == "READY", job
    return job


def application(client) -> str:
    job = ready_framework(client)
    response = client.post("/api/applications", json={"topic_id": fx.TOPIC, "title": "Synthetic application",
                                                     "framework_id": job["framework_id"]})
    assert response.status_code == 201, response.text
    return response.json()["proposal_id"]


def upload(client, proposal_id: str, data: bytes, name: str = "draft.docx", role: str = "draft"):
    return client.post(f"/api/proposals/{proposal_id}/documents", data={"role": role},
                       files={"file": (name, data)})


def finish(client, run_id: str) -> dict:
    for _ in range(600):
        status = client.get(f"/api/runs/{run_id}").json()
        if status["status"] not in ("QUEUED", "RUNNING"):
            return status
        time.sleep(0.1)
    raise AssertionError("run did not finish in 60 s")
