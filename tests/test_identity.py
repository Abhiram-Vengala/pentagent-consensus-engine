"""Name and acronym on the report, and a confirmation screen that asks for nothing. Invented text only."""
from casi_helpers import app, application, finish, upload
import casi_fixtures as fx
import eic_fixtures as eic_fx
from api import identity

PORTAL = """Proposal acronym: DEMO
1 - General information
Acronym DEMO
Proposal title A Synthetic Substrate (DEMO): A New Paradigm for
an Invented World
Note that for technical reasons, some characters are not accepted.
"""


def test_name_and_acronym_are_read_from_portal_and_cover_text():
    assert identity.find(PORTAL) == {"name": "A Synthetic Substrate (DEMO): A New Paradigm for an Invented World",
                                     "acronym": "DEMO"}
    assert identity.find("Title of the proposal: Invented study\n\nAcronym: INV-2 #@APP@#\n") == {
        "name": "Invented study", "acronym": "INV-2"}


def test_nothing_is_guessed():
    assert identity.find("The acronym of the proposal should be short.\nProposal titles matter.") == {
        "name": "", "acronym": ""}


def evaluate(client, pid):
    started = client.post(f"/api/proposals/{pid}/evaluate", json={
        "profile": "fake", "confirm_public": True, "proceed_anyway": True, "acknowledge": True})
    assert started.status_code == 202, started.text
    run_id = started.json()["run_id"]
    finish(client, run_id)
    return run_id, client.get(f"/api/runs/{run_id}/result").json()


def test_a_part_b_without_participants_or_letters_runs_with_nothing_asked(tmp_path):
    with app(tmp_path) as client:
        made = client.post("/api/applications", json={"topic_id": eic_fx.TOPIC, "title": "x", "stage": "stage1"})
        pid = made.json()["proposal_id"]
        assert upload(client, pid, eic_fx.short_proposal(), "short.pdf").status_code == 201
        sent = client.post(f"/api/proposals/{pid}/eic", json={})
        assert sent.status_code == 200 and sent.json()["organisations"] is None
        _, result = evaluate(client, pid)
        assert result["programme_result"]["eligibility"]["notice"] is None


def test_the_reports_carry_name_and_acronym(tmp_path):
    with app(tmp_path) as client:
        pid = application(client)
        client.post(f"/api/proposals/{pid}/template")
        upload(client, pid, fx.draft_docx(extra="Acronym: DEMO"))
        run_id, result = evaluate(client, pid)
        assert result["identity"]["acronym"] == "DEMO"
        for page in ("esr", "esr/audit"):
            assert "DEMO" in client.get(f"/api/runs/{run_id}/{page}").text, page
