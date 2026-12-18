"""The whole flow through the API with the fake provider: upload, check, gate, evaluate, audit."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import casi_fixtures as fx
from casi_helpers import app, application, finish, settings, upload


def evaluate(client, pid, **body):
    return client.post(f"/api/proposals/{pid}/evaluate", json=body)


def test_end_to_end_from_pasted_id_to_audited_result(tmp_path):
    with app(tmp_path) as client:
        pid = application(client)
        document = upload(client, pid, fx.draft_docx()).json()
        assert document["status"] == "READY" and Path(client.app.state.casi.data_dir).is_dir()
        report = client.post(f"/api/proposals/{pid}/check").json()
        assert report["counts"]["action_required"] == 0 and report["package"]["problems"] == []
        unreviewed = evaluate(client, pid)  # a .docx page count cannot be computed: needs review
        assert unreviewed.json()["error"]["code"] == "review_required"
        started = evaluate(client, pid, acknowledge=True)
        assert started.status_code == 202, started.text
        run_id = started.json()["run_id"]
        assert finish(client, run_id)["status"] == "VALID"
        protocol = json.loads((tmp_path / "runs" / run_id / "inputs" / "protocol.json").read_text("utf-8"))
        assert protocol["protocol_id"].startswith("horizon-ria-full-2026-2027-")
        assert [d["threshold"] for d in protocol["dimensions"]] == [3, 3, 3]
        assert "synthetic methods for testing fictional cryptography" in protocol["evaluation_objective"]
        result = client.get(f"/api/runs/{run_id}/result").json()
        trace = result["traceability"]
        assert trace["status"] == "auto_extracted" and trace["topic_id"] == fx.TOPIC
        assert trace["sources"][0]["sha256"] and trace["rules"][0]["quote"] and trace["rules"][0]["page"]
        assert result["topic_title"].startswith(fx.TOPIC + " SYNTHETIC")
        assert client.get(f"/api/runs/{run_id}/verify").json() == {"intact": True, "problems": []}
        assert client.get(f"/api/proposals").json()[0]["flow"] == "documents"
        assert client.delete(f"/api/documents/{document['id']}").json()["error"]["code"] == "in_use"
        replay = client.get(f"/api/versions/{started.json()['version_id']}/replay-sources").json()
        assert [r["source_run_id"] for r in replay] == [run_id]
    with app(tmp_path, offline=True) as client:  # everything is still there after a restart
        space = client.get(f"/api/proposals/{pid}/workspace").json()
        assert space["framework"]["status"] == "auto_extracted" and space["template"]["available"]
        assert space["documents"][0]["filename"] == "draft.docx" and not space["report"]["stale"]
        assert client.get(f"/api/runs/{run_id}").json()["status"] == "VALID"


def test_gate_needs_acknowledgement_and_public_confirmation(tmp_path, monkeypatch):
    for key in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.setenv(key, "not-a-real-key")
    with app(tmp_path) as client:
        pid = application(client)
        assert evaluate(client, pid).json()["error"]["code"] == "no_draft"
        upload(client, pid, fx.draft_docx(skip=("2",)))
        blocked = evaluate(client, pid, acknowledge=True)  # a confirmed gap cannot be ticked past
        assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "compatibility_blocked"
        upload(client, pid, fx.draft_docx())
        unconfirmed = evaluate(client, pid, acknowledge=True, profile="dev-free")
        assert unconfirmed.json()["error"]["code"] == "confirm_public_required"
        allowed = evaluate(client, pid, acknowledge=True)
        assert allowed.status_code == 202
        finish(client, allowed.json()["run_id"])
        again = client.post(f"/api/versions/{allowed.json()['version_id']}/runs", json={"profile": "dev-free"})
        assert again.json()["error"]["code"] == "confirm_public_required"


def test_rejected_or_missing_framework_blocks_evaluation(tmp_path):
    with app(tmp_path) as client:
        pid = application(client)
        upload(client, pid, fx.draft_docx())
        framework = client.get(f"/api/proposals/{pid}/workspace").json()["framework"]
        client.post(f"/api/frameworks/{framework['id']}/reject", json={"name": "Reviewer"})
        assert evaluate(client, pid).json()["error"]["code"] == "framework_rejected"
        bare = client.post("/api/applications", json={"topic_id": fx.TOPIC}).json()["proposal_id"]
        upload(client, bare, fx.draft_docx())
        assert evaluate(client, bare).json()["error"]["code"] == "no_framework"


def test_upload_rules(tmp_path):
    with app(tmp_path) as client:
        pid = application(client)
        assert upload(client, pid, fx.template_pdf(), "t.pdf").json()["error"]["code"] == "template_as_draft"
        assert upload(client, pid, b"MZ binary", "x.docx").json()["error"]["code"] == "wrong_type"
        assert upload(client, pid, fx.draft_docx(), role="other").status_code == 400
        assert upload(client, "prop_missing", fx.draft_docx()).status_code == 404
        scanned = upload(client, pid, fx.pdf([[]]), "scan.pdf").json()
        assert scanned["status"] == "FAILED" and "image-only" in scanned["warnings"][0]
        assert client.post(f"/api/proposals/{pid}/check").json()["error"]["code"] == "draft_unreadable"
        good = upload(client, pid, fx.draft_docx()).json()
        assert good["version_no"] == 2
        assert client.get(f"/api/documents/{good['id']}/structure").json()["blocks"]
        assert client.delete(f"/api/documents/{good['id']}").status_code == 200
        assert [d["id"] for d in client.get(f"/api/proposals/{pid}/documents").json()] == [scanned["id"]]


def test_missing_template_can_be_uploaded_by_hand(tmp_path):
    def no_template(request):
        if "/temp-form/af/" in str(request.url):
            return fx.httpx.Response(404)
        return fx.transport().handle_request(request)

    with app(tmp_path, transport=fx.httpx.MockTransport(no_template)) as client:
        client.post("/api/resolve", json={"input": fx.TOPIC})
        job = client.post("/api/rules-jobs", json={"topic_id": fx.TOPIC}).json()
        assert job["state"] == "READY" and job["needs_upload"] == ["application_form"] and job["template_url"]
        pid = client.post("/api/applications", json={"topic_id": fx.TOPIC,
                                                    "framework_id": job["framework_id"]}).json()["proposal_id"]
        upload(client, pid, fx.draft_docx())
        assert evaluate(client, pid).json()["error"]["code"] == "template_required"
        assert upload(client, pid, fx.template_pdf(), "template.pdf", "template").status_code == 201
        assert client.get(f"/api/proposals/{pid}/workspace").json()["template"]["origin"] == "upload"
        assert evaluate(client, pid, acknowledge=True).status_code == 202


def test_foreign_web_pages_cannot_post_to_the_local_api(tmp_path):
    with app(tmp_path) as client:
        evil = client.post("/api/sources/upload", headers={"Origin": "https://evil.test"},
                           data={"kind": "general_annexes", "topic_id": fx.TOPIC},
                           files={"file": ("a.pdf", fx.annexes())})
        assert evil.status_code == 403 and evil.json()["error"]["code"] == "origin_not_allowed"
        own = client.post("/api/resolve", json={"input": fx.TOPIC}, headers={"Origin": "http://localhost:5173"})
        assert own.status_code == 200


def test_pdf_draft_and_fallback_framework(tmp_path):
    with app(tmp_path) as client:
        client.post("/api/resolve", json={"input": fx.TOPIC})
        fallback = client.post("/api/frameworks/fallback", json={}).json()
        pid = client.post("/api/applications", json={"topic_id": fx.TOPIC,
                                                    "framework_id": fallback["id"]}).json()["proposal_id"]
        lines = ["SYNTHETIC PDF draft for tests only."]
        for number, title, guidance in fx.SECTIONS:
            lines.append(f"{number} {title}")
            if guidance:
                words = fx.body(title).split()
                lines += [" ".join(words[i:i + 12]) for i in range(0, len(words), 12)]
        lines.append("Table 3.1a: List of work packages")
        assert upload(client, pid, fx.pdf([lines]), "draft.pdf").json()["status"] == "READY"
        report = client.post(f"/api/proposals/{pid}/check").json()
        assert report["counts"]["action_required"] == 0, report["issues"]
        assert all(s["matched"] for s in report["sections"])
        started = evaluate(client, pid)
        assert started.status_code == 202, started.text
        assert finish(client, started.json()["run_id"])["status"] == "VALID"
        result = client.get(f"/api/runs/{started.json()['run_id']}/result").json()
        assert result["traceability"]["status"] == "fallback_default"


def test_live_check_tool_reports_the_chain(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import live_check
    report = tmp_path / "report.txt"
    assert live_check.main([fx.TOPIC], settings(tmp_path), report) == 0
    text = report.read_text(encoding="utf-8")
    assert "RULES JOB READY" in text and "criterion_threshold = 3.0" in text and "section 3.2" in text
