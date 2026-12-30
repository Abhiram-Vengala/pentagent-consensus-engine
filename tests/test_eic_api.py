"""EIC Pathfinder Open 2027 Stage 1 through the API: synthetic documents, fake provider, no network."""
import json

import pytest

from casi_helpers import app, finish, upload
import casi_fixtures as fx
import eic_fixtures as eic_fx
from api.programmes import eic, registry

TOPIC = eic_fx.TOPIC


@pytest.fixture
def client(tmp_path):
    with app(tmp_path) as running:
        yield running


def proposal(client, data=None, stage="stage1") -> str:
    made = client.post("/api/applications", json={"topic_id": TOPIC, "title": "Synthetic EIC", "stage": stage})
    assert made.status_code == 201, made.text
    pid = made.json()["proposal_id"]
    sent = upload(client, pid, data or eic_fx.short_proposal(), "short.pdf")
    assert sent.status_code == 201, sent.text
    return pid


def letters(client, pid, count) -> list[str]:
    out = []
    for n in range(count):
        sent = upload(client, pid, eic_fx.letter(n), f"letter{n}.pdf", "commitment_letter")
        assert sent.status_code == 201, sent.text
        out.append(sent.json()["id"])
    return out


def details(client, pid, organisations=3, ids=(), tick=True):
    return client.post(f"/api/proposals/{pid}/eic",
                       json={"organisations": organisations, "public_text_confirmed": tick, "letter_ids": list(ids)})


def evaluate(client, pid, **extra):
    return client.post(f"/api/proposals/{pid}/evaluate",
                       json={"profile": "fake", "confirm_public": True, "proceed_anyway": True,
                             "acknowledge": True, **extra})


def run(client, pid) -> dict:
    started = evaluate(client, pid)
    assert started.status_code == 202, started.text
    run_id = started.json()["run_id"]
    status = finish(client, run_id)
    result = client.get(f"/api/runs/{run_id}/result")
    assert result.status_code == 200, (status, result.text)
    return result.json()


def test_call_is_identified_from_the_reviewed_rules_without_a_network_call(tmp_path):
    seen: list = []
    with app(tmp_path, transport=fx.transport(seen=seen)) as client:
        _identified(client)
    assert not any("general-annexes" in url or "temp-form" in url for url in seen)


def _identified(client):
    found = client.get(f"/api/opportunities/{TOPIC}").json()
    assert found["topic_id"] == TOPIC and found["two_stage"] and found["deadlines"] == ["2027-02-25"]
    assert found["action_type"] == ""
    job = client.post("/api/rules-jobs", json={"topic_id": TOPIC}).json()
    assert job["state"] == "READY" and job["stage"] == "stage1"
    framework = client.get(f"/api/frameworks/{job['framework_id']}").json()
    assert framework["protocol_id"] == eic.PROTOCOL_ID


def test_eic_ids_are_detected_in_an_uploaded_file(client):
    data = fx.pdf([[f"Synthetic proposal for {TOPIC}", "Invented text."]])
    response = client.post("/api/detect-ids", files={"file": ("short.pdf", data)})
    assert response.status_code == 200, response.text
    assert TOPIC in response.text


@pytest.mark.parametrize("identifier", [
    "HORIZON-EIC-2024-PATHFINDEROPEN-01", "HORIZON-EIC-2027-ACCELERATOROPEN-01",
    "HORIZON-EIC-2027-TRANSITIONOPEN-01", "HORIZON-EIC-2027-PATHFINDERCHALLENGES-01-01",
    "HORIZON-EIC-2027-PATHFINDEROPEN-02"])
def test_other_eic_calls_are_refused_and_never_get_horizon_rules(client, tmp_path, identifier):
    for response in (client.get(f"/api/opportunities/{identifier}"),
                     client.post("/api/rules-jobs", json={"topic_id": identifier}),
                     client.post("/api/applications", json={"topic_id": identifier, "title": "x"}),
                     client.post("/api/resolve", json={"input": identifier})):
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "unsupported_call"


def test_the_second_stage_is_refused(client, tmp_path):
    job = client.post("/api/rules-jobs", json={"topic_id": TOPIC, "stage": "full"})
    assert job.status_code == 422 and job.json()["error"]["code"] == "unsupported_call"
    made = client.post("/api/applications", json={"topic_id": TOPIC, "title": "x", "stage": "full"})
    assert made.status_code == 422 and made.json()["error"]["code"] == "unsupported_call"


def test_horizon_and_eic_rules_cannot_be_swapped(client, tmp_path):
    pid = proposal(client)
    assert client.post("/api/resolve", json={"input": fx.TOPIC}).status_code == 200
    horizon = client.post("/api/rules-jobs", json={"topic_id": fx.TOPIC}).json()["framework_id"]
    eic_id = client.post("/api/rules-jobs", json={"topic_id": TOPIC}).json()["framework_id"]
    swapped = client.post(f"/api/proposals/{pid}/framework", json={"framework_id": horizon})
    assert swapped.status_code == 422, swapped.text
    reverse = client.post("/api/applications",
                          json={"topic_id": fx.TOPIC, "title": "x", "framework_id": eic_id})
    assert reverse.status_code == 422, reverse.text
    made = client.post("/api/applications", json={"topic_id": TOPIC, "title": "x", "stage": "stage1",
                                                  "framework_id": horizon})
    assert made.status_code == 422
    # the Horizon fallback belongs to no call, so it can be made, but never used for an EIC proposal
    fallback = client.post("/api/frameworks/fallback", json={}).json()["id"]
    assert client.post(f"/api/proposals/{pid}/framework", json={"framework_id": fallback}).status_code == 422


def test_upload_rules(client, tmp_path):
    pid = proposal(client)
    wrong = upload(client, pid, eic_fx.docx(), "short.docx")
    assert wrong.status_code == 400 and "PDF" in wrong.json()["error"]["message"]
    assert upload(client, pid, eic_fx.letter(1), "x.pdf", "template").status_code == 400


def test_letters_are_counted_once_each_and_missing_ones_reported(client, tmp_path):
    pid = proposal(client)
    ids = letters(client, pid, 2)
    again = upload(client, pid, eic_fx.letter(0), "copy.pdf", "commitment_letter").json()["id"]
    answer = details(client, pid, 4, [*ids, again]).json()
    assert answer == {"organisations": 4, "letters": 2, "letters_missing": 2}
    assert details(client, pid, 4, ["doc_nope"]).status_code == 400
    assert details(client, pid, 0).status_code == 400


def test_no_tick_is_asked_for_but_the_details_are_still_needed(client, tmp_path):
    pid = proposal(client)
    refused = evaluate(client, pid)
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "eic_details_required"
    assert details(client, pid, tick=False).status_code == 200
    assert evaluate(client, pid).status_code == 202


def test_a_run_reports_the_weighted_result_and_keeps_letters_out_of_the_model_input(client, tmp_path):
    pid = proposal(client, eic_fx.short_proposal(implementation=True))
    details(client, pid, 3, letters(client, pid, 2))
    result = run(client, pid)
    report = result["programme_result"]
    assert result["status"] == "VALID" and report["valid"]
    assert len(report["evaluator_scores"]) == 5
    assert [c["axis_id"] for c in report["criteria"]] == [c["id"] for c in registry.rules(TOPIC)["criteria"]]
    total = 0.0
    for criterion in report["criteria"]:
        scores = [row["scores"][criterion["axis_id"]] for row in report["evaluator_scores"]]
        assert criterion["score"] == pytest.approx(sum(scores) / 5, abs=1e-4)
        assert criterion["meets"] == (sum(scores) / 5 >= criterion["threshold"] - 1e-9)
        total += criterion["weight"] * sum(scores) / 5
    assert report["total"] == pytest.approx(total, abs=1e-4)
    assert result["indicative"] == {"total_median": report["total"], "total_mean": report["total"],
                                    "threshold": None}
    assert result["final_recommendation"] == report["outcome"]
    assert "1 of 3 letters of commitment is missing" in report["eligibility"]["line"]
    stored = "".join(p.read_text(encoding="utf-8", errors="ignore")
                     for p in (tmp_path / "runs").rglob("*") if p.is_file())
    assert "Synthetic Excellence text" in stored and "SECRETLETTERWORD" not in stored
    for suffix in ("esr", "esr/audit", "esr.docx", "report"):
        response = client.get(f"/api/runs/{result['run_id']}/{suffix}")
        assert response.status_code == 200, (suffix, response.text[:300])
    esr = client.get(f"/api/runs/{result['run_id']}/esr").text.lower()
    assert "average" in esr
    improve = client.get(f"/api/runs/{result['run_id']}/improve")
    assert improve.status_code == 409 and improve.json()["error"]["code"] == "unsupported_call"


def test_pages_over_the_limit_are_not_assessed(client, tmp_path):
    pid = proposal(client, eic_fx.short_proposal(excellence_pages=9, impact_pages=3))
    details(client, pid, 3, letters(client, pid, 3))
    result = run(client, pid)
    eligibility = result["programme_result"]["eligibility"]
    assert eligibility["section_pages"] == 12 and "over_page_limit" in eligibility["issues"]
    stored = "".join(p.read_text(encoding="utf-8", errors="ignore")
                     for p in (tmp_path / "runs").rglob("*") if p.is_file())
    assert "Impact text on page 1," in stored and "Impact text on page 2," not in stored
