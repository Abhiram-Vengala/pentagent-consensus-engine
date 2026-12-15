"""Framework extraction and review. The annexes are SYNTHETIC and imitate the expected layout."""
from __future__ import annotations

import casi_fixtures as fx
import pytest
from casi_helpers import app, ready_framework
from pentagent.protocol import load_protocol

from api.framework import builder
from api.pdftext import normalise, read_pdf

SOURCE = {"sha256": "ab" * 32, "title": "General Annexes (synthetic)", "url": "x", "period": "2026-2027",
          "retrieved_at": "2026-12-11T00:00:00+00:00", "origin": "download"}


def build(data: bytes, action="RIA", stage="full"):
    return builder.build(read_pdf(data, with_spans=True), SOURCE, action, stage, "2026-12-11T00:00:00+00:00")


def test_criteria_thresholds_scale_and_quotes():
    data = fx.annexes()
    protocol, record = build(data)
    load_protocol(protocol)
    assert [c["id"] for c in record["criteria"]] == ["excellence", "impact", "implementation"]
    assert [c["threshold"] for c in record["criteria"]] == [3, 3, 3]
    assert record["overall_threshold"] == 10 and record["scale"] == {"min": 0, "max": 5, "step": 0.5}
    assert [c["weight"] for c in record["criteria"]] == [1, 1, 1]
    assert all(len(c["aspects"]) == 2 for c in record["criteria"])
    text = normalise(" ".join(p["text"] for p in read_pdf(data))).replace(" ", "")
    for number in record["numbers"].values():
        assert number["quote"].replace(" ", "") in text and number["page"] == 2
    assert record["checks"]["step"] == "default_not_found_in_source"
    assert protocol["provenance"]["status"] == "auto_extracted"


def test_innovation_action_weights_impact_and_first_stage_has_two_criteria():
    _, ia = build(fx.annexes(), action="IA")
    assert [c["weight"] for c in ia["criteria"]] == [1, 1.5, 1]
    protocol, first = build(fx.annexes(), stage="stage1")
    assert [c["id"] for c in first["criteria"]] == ["excellence", "impact"]
    assert [c["threshold"] for c in first["criteria"]] == [4, 4] and first["overall_threshold"] is None
    assert [len(c["aspects"]) for c in first["criteria"]] == [1, 1]  # the bold ones
    load_protocol(protocol)


def test_a_missing_number_stays_empty_and_is_flagged():
    _, record = build(fx.annexes(overall=False))
    assert record["overall_threshold"] is None
    assert "overall_threshold" in record["checks"]["numbers_missing"]


def test_unsupported_action_type_and_wrong_document_are_refused():
    with pytest.raises(builder.FrameworkError) as error:
        build(fx.annexes(), action="TMA")
    assert error.value.code == "unsupported_action_type"
    with pytest.raises(builder.FrameworkError) as error:
        build(fx.template_pdf())
    assert error.value.code == "section_not_found"


def test_job_is_cached_and_a_changed_document_builds_a_new_version(tmp_path):
    with app(tmp_path) as client:
        first = ready_framework(client)
        assert [s["state"] for s in first["steps"]] == ["done"] * 5
        assert {s["kind"] for s in first["sources"]} == {"work_programme", "general_annexes", "application_form"}
        assert any("exception" in r["keywords"] for r in first["rules"])
        again = client.post("/api/rules-jobs", json={"topic_id": fx.TOPIC}).json()
        assert again["framework_id"] == first["framework_id"]
    with app(tmp_path, transport=fx.transport(annex=fx.annexes(half=True))) as client:
        changed = client.post("/api/rules-jobs", json={"topic_id": fx.TOPIC, "refresh": True}).json()
        assert changed["framework_id"] != first["framework_id"]
        assert client.get(f"/api/frameworks/{changed['framework_id']}").json()["checks"]["step"] == "stated in source"


def test_unreachable_annexes_fail_visibly_and_can_be_uploaded(tmp_path):
    def no_annexes(request):
        if "general-annexes" in str(request.url):
            raise fx.httpx.ConnectError("down")
        return fx.transport().handle_request(request)

    with app(tmp_path, transport=fx.httpx.MockTransport(no_annexes)) as client:
        client.post("/api/resolve", json={"input": fx.TOPIC})
        job = client.post("/api/rules-jobs", json={"topic_id": fx.TOPIC}).json()
        assert job["state"] == "FAILED" and job["needs_upload"] == ["general_annexes"]
        assert job["framework_id"] is None and "Cannot reach" in job["error"]
        uploaded = client.post("/api/sources/upload", data={"kind": "general_annexes", "topic_id": fx.TOPIC},
                               files={"file": ("annex.pdf", fx.annexes())})
        assert uploaded.status_code == 201 and uploaded.json()["origin"] == "upload"
        job = client.post("/api/rules-jobs", json={"topic_id": fx.TOPIC}).json()
        assert job["state"] == "READY"


def test_review_aspects_rejection_and_source_viewer(tmp_path):
    with app(tmp_path) as client:
        fid = ready_framework(client)["framework_id"]
        url = f"/api/frameworks/{fid}"
        invented = client.post(f"{url}/aspects", json={"criterion": "excellence",
                                                       "aspects": ["An aspect that nobody ever wrote down."]})
        assert invented.status_code == 400 and invented.json()["error"]["code"] == "quote_not_found"
        assert client.post(f"{url}/verify", json={"name": " "}).status_code == 400
        verified = client.post(f"{url}/verify", json={"name": "A. Reviewer"}).json()
        assert (verified["status"], verified["verified_by"]) == ("verified", "A. Reviewer")
        assert verified["verified_at"]
        sha = verified["source"]["sha256"]
        assert "threshold" in client.get(f"/api/sources/{sha}/pages/2").json()["text"]
        assert client.get("/api/sources/nothing/pages/1").status_code == 404
        assert client.post(f"{url}/reject", json={"name": "A. Reviewer"}).json()["status"] == "rejected"


def test_fallback_is_labelled(tmp_path):
    with app(tmp_path) as client:
        framework = client.post("/api/frameworks/fallback", json={}).json()
        assert framework["status"] == "fallback_default"
        refused = client.post(f"/api/frameworks/{framework['id']}/verify", json={"name": "X"})
        assert refused.status_code == 409


def test_number_patterns_on_wording_reported_from_the_real_annexes():
    """Short sentences as a web fetch of the 2026-2027 General Annexes reported them (2026-12-11).
    This checks the patterns only, not the real PDF's layout."""
    from api.framework import annexes
    lines = ["For full applications, each criterion will be scored out of 5.",
             "The threshold for individual criteria will be 3.",
             "The overall threshold, applying to the sum of the three individual scores, will be 10.",
             "To determine the ranking for \u2018Innovation actions\u2019, the score for \u2018Impact\u2019 will be "
             "given a weight of 1.5.",
             "The threshold for both individual criteria will be 4."]
    found = annexes.find_numbers(annexes.Text([(23, line) for line in lines]))
    assert {k: v["value"] for k, v in found.items()} == {
        "max_score": 5, "criterion_threshold": 3, "overall_threshold": 10, "impact_weight_ia": 1.5,
        "stage1_threshold": 4}
    assert found["max_score"]["quote"] == lines[0]
