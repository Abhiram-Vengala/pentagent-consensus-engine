""""Evaluate anyway": the override of blocking structure items, its record, and the template-match summary."""
from __future__ import annotations

import io
import sqlite3

import pytest

import casi_fixtures as fx
from casi_helpers import app, application, finish, upload

from api import db
from api.casi import TEMPLATE_MATCH_MIN_SHARE, template_match

NOTE = "unresolved structure issue"


def evaluate(client, pid, **body):
    return client.post(f"/api/proposals/{pid}/evaluate", json=body)


def records(tmp_path):
    with db.connect(tmp_path / "casi.db") as con:
        return db.rows(con, "SELECT * FROM run_overrides")


def test_override_off_still_blocks_and_on_is_recorded_and_shown(tmp_path):
    with app(tmp_path) as client:
        pid = application(client)
        upload(client, pid, fx.draft_docx(skip=("2",)))
        count = client.post(f"/api/proposals/{pid}/check").json()["counts"]["action_required"]
        for body in ({"acknowledge": True}, {"acknowledge": True, "proceed_anyway": False}):
            blocked = evaluate(client, pid, **body)
            assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "compatibility_blocked"
        assert records(tmp_path) == []
        # the review gate is not affected by the override
        assert evaluate(client, pid, proceed_anyway=True).json()["error"]["code"] == "review_required"
        started = evaluate(client, pid, acknowledge=True, proceed_anyway=True)
        assert started.status_code == 202, started.text
        run_id = started.json()["run_id"]
        assert finish(client, run_id)["status"] == "VALID"
        [record] = records(tmp_path)
        assert record["run_id"] == run_id and record["action_required"] == count and record["needs_review"] >= 1
        note = f"Run started with {count} {NOTE}s."
        assert client.get(f"/api/runs/{run_id}").json()["structure_note"] == note
        assert client.get(f"/api/runs/{run_id}/result").json()["structure_note"] == note
        for path in ("esr", "esr/audit", "report"):
            assert note in client.get(f"/api/runs/{run_id}/{path}").text, path
        from docx import Document
        word = Document(io.BytesIO(client.get(f"/api/runs/{run_id}/esr/audit.docx").content))
        assert note in [p.text for p in word.paragraphs]
        assert client.get(f"/api/runs/{run_id}/verify").json()["intact"]
        # running the same text again keeps the note
        again = client.post(f"/api/versions/{started.json()['version_id']}/runs", json={"profile": "fake"})
        finish(client, again.json()["run_id"])
        assert client.get(f"/api/runs/{again.json()['run_id']}").json()["structure_note"] == note


def test_no_record_when_there_is_nothing_to_override(tmp_path):
    with app(tmp_path) as client:
        pid = application(client)
        upload(client, pid, fx.draft_docx())
        started = evaluate(client, pid, acknowledge=True, proceed_anyway=True)
        run_id = started.json()["run_id"]
        finish(client, run_id)
        assert records(tmp_path) == []
        assert client.get(f"/api/runs/{run_id}/result").json()["structure_note"] is None
        assert NOTE not in client.get(f"/api/runs/{run_id}/esr").text


def test_override_keeps_the_public_confirmation(tmp_path, monkeypatch):
    for key in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.setenv(key, "not-a-real-key")
    with app(tmp_path) as client:
        pid = application(client)
        upload(client, pid, fx.draft_docx(skip=("2",)))
        refused = evaluate(client, pid, acknowledge=True, proceed_anyway=True, profile="dev-free")
        assert refused.json()["error"]["code"] == "confirm_public_required"
        unknown = evaluate(client, pid, proceed_anyway=True, profile="nope")
        assert unknown.json()["error"]["code"] == "unknown_profile"
        assert records(tmp_path) == []


def test_an_existing_database_gets_the_new_table_on_start(tmp_path):
    with app(tmp_path):
        pass
    con = sqlite3.connect(tmp_path / "casi.db")
    con.execute("DROP TABLE run_overrides")
    con.commit()
    con.close()
    with app(tmp_path):
        assert records(tmp_path) == []


def sections(found: int, total: int = 10, requirement: str = "mandatory"):
    return [{"requirement": requirement, "not_applicable": False, "matched": i < found} for i in range(total)]


@pytest.mark.parametrize("found, looks", [(0, False), (2, False), (3, True), (10, True)])
def test_template_match_threshold(found, looks):
    assert TEMPLATE_MATCH_MIN_SHARE == 0.3
    assert template_match(sections(found))["looks_like_template"] is looks


def test_template_match_ignores_optional_and_claims_nothing_without_sections():
    assert template_match(sections(0, requirement="optional"))["looks_like_template"]
    assert template_match([])["looks_like_template"]
    assert template_match(sections(3) + sections(0, 20, "conditional"))["looks_like_template"]


def test_report_says_whether_the_draft_looks_like_the_template(tmp_path):
    with app(tmp_path) as client:
        pid = application(client)
        for skip, looks in (((), True), (("1", "2"), True), (("1", "2", "3"), False)):
            upload(client, pid, fx.draft_docx(skip=skip, extra="Unrelated words about something else. " * 10))
            report = client.post(f"/api/proposals/{pid}/check").json()
            assert report["template_match"]["looks_like_template"] is looks, skip
        # a draft that matches nothing can still be run by the user's own choice, with all its text
        started = evaluate(client, pid, acknowledge=True, proceed_anyway=True)
        assert started.status_code == 202, started.text
        finish(client, started.json()["run_id"])
