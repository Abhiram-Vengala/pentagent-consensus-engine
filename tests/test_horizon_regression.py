"""Horizon behaviour that adding EIC must not change: identification, framework selection, the template
comparison, evaluation and the shape of the API answers. Synthetic documents, fake provider, no network."""
import pytest

from casi_helpers import app, application, finish, ready_framework, upload
import casi_fixtures as fx
from api import sources
from api.programmes import registry


@pytest.fixture
def client(tmp_path):
    with app(tmp_path) as running:
        yield running


def test_horizon_identifiers_are_not_treated_as_eic():
    for identifier in (fx.TOPIC, fx.CALL, "HORIZON-CL4-2027-01-DIGITAL-01", "HORIZON-MSCA-2026-DN-01",
                       "HORIZON-EIE-2027-CONNECT-01", "ERC-2027-STG"):
        assert not registry.is_eic(identifier), identifier
    assert sources.period_of(fx.TOPIC)


def test_opportunity_and_framework_selection(client):
    found = client.get(f"/api/opportunities/{fx.TOPIC}")
    assert client.post("/api/resolve", json={"input": fx.TOPIC}).status_code == 200
    found = client.get(f"/api/opportunities/{fx.TOPIC}").json()
    assert found["topic_id"] == fx.TOPIC and found["action_type"]
    job = ready_framework(client)
    framework = client.get(f"/api/frameworks/{job['framework_id']}").json()
    assert framework["protocol_id"].startswith("horizon-") and len(framework["criteria"]) == 3


def test_template_comparison_and_evaluation(client):
    pid = application(client)
    assert client.post(f"/api/proposals/{pid}/template").status_code == 201
    assert upload(client, pid, fx.draft_docx()).status_code == 201
    check = client.post(f"/api/proposals/{pid}/check", json={})
    assert check.status_code == 201, check.text
    report = check.json()
    assert report["sections"] and "eic" not in report
    body = {"profile": "fake", "acknowledge": True, "proceed_anyway": True, "confirm_public": True}
    started = client.post(f"/api/proposals/{pid}/evaluate", json=body)
    assert started.status_code == 202, started.text
    run_id = started.json()["run_id"]
    finish(client, run_id)
    result = client.get(f"/api/runs/{run_id}/result").json()
    assert result["status"] == "VALID" and len(result["criteria"]) == 3 and len(result["evaluators"]) == 5
    assert "programme_result" not in result and result["indicative"]["threshold"] == 10
    medians = sum(c["median"] for c in result["criteria"])
    assert result["indicative"]["total_median"] == pytest.approx(medians)
    for suffix in ("esr", "esr/audit", "esr.docx", "report", "improve"):
        assert client.get(f"/api/runs/{run_id}/{suffix}").status_code == 200, suffix
    refused = client.post(f"/api/proposals/{pid}/eic",
                          json={"organisations": 3, "public_text_confirmed": True})
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "not_eic"


def test_horizon_uploads_are_unchanged(client):
    pid = application(client)
    assert upload(client, pid, fx.draft_docx()).status_code == 201  # Word drafts stay accepted
    assert upload(client, pid, fx.draft_docx(), role="commitment_letter").status_code == 400
