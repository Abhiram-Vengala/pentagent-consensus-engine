"""A Portal-style PDF (administrative forms, Part B, receipt page) and the estimated potential score.
Invented names and numbers only; fake provider, no network."""
import json

import pytest

from casi_helpers import app, application, finish, upload
import casi_fixtures as fx
from api import potential
from api.documents import extract
from api.programmes import eic, prefill, registry
from pentagent.providers.fake import FakeProvider

TOPIC = "HORIZON-EIC-2026-PATHFINDEROPEN-01"
WORDS = ("amber birch cedar delta ember fjord glade heath iris juniper kelp larch moss nettle oak pine quartz "
         "reed sage thyme umber vale willow yarrow zinc").split()


def lines(*texts):
    return [(50, 800 - 40 * n, text, False) for n, text in enumerate(texts)]


def portal_pdf(part_b=(10, 6, 6), receipt=True, budget=True):
    pages = [
        lines(f"Topic: {TOPIC}", "Application Forms", "Contact Jane Example jane@example.org"),
        lines("List of participants", "1 Alpha University EL", "2 Beta Institute DE", "3 Gamma Lab FR"),
    ]
    if budget:
        pages.append(lines("3 - Budget", "Alpha University 1 250 000", "Beta Institute 900 500",
                           "Total 2 150 500"))
    for heading, count in zip(("1. Excellence", "2. Impact", "3. Implementation"), part_b):
        for n in range(count):
            head = [(50, 800, heading, True)] if n == 0 else []
            word = WORDS[len(pages) % len(WORDS)]
            pages.append(head + [(50, 740, f"Synthetic {word} {heading[3:]} text, write to pi@example.org.", False)])
    if receipt:
        pages.append(lines("This electronic receipt is a digitally signed version of the document."))
    return fx.pdf(pages)


@pytest.fixture
def client(tmp_path):
    with app(tmp_path) as running:
        yield running


def rules():
    return registry.rules(TOPIC)


def test_organisations_and_budget_are_read_from_the_pdf():
    assert prefill.read(portal_pdf()) == {"organisations": 3, "budget_in_pdf": True}
    assert prefill.read(portal_pdf(budget=False))["budget_in_pdf"] is False


def test_organisations_from_participant_codes_and_unknown_stays_unknown():
    assert prefill.organisations({1: "PIC Legal name\n999999991 A", 2: "PIC 999999992", 3: "PIC 999999992"}) == 2
    assert prefill.organisations({1: "Nothing here about who takes part."}) is None
    assert prefill.organisations({5: "List of participants\n1 Alpha\n2 Beta\n3\n4\n"}) == 2


def test_admin_forms_receipt_page_and_emails_are_not_sent_to_models():
    extracted = extract.extract(portal_pdf(), "pdf")
    sections, found = eic.build_sections(extracted, rules())
    assert found["section_pages"] == 22 and found["cut_after_page"] is None
    text = json.dumps(sections)
    for private in ("Jane", "Alpha University", "example.org", "electronic receipt", "2 150 500"):
        assert private not in text, private


def test_a_page_really_over_the_limit_is_still_reported():
    _, found = eic.build_sections(extract.extract(portal_pdf(part_b=(10, 6, 7)), "pdf"), rules())
    assert found["cut_after_page"] is not None


def test_nothing_is_asked_that_the_pdf_answers(client):
    read = client.post("/api/eic/read", files={"file": ("p.pdf", portal_pdf())})
    assert read.json() == {"organisations": 3, "budget_in_pdf": True}
    pid = client.post("/api/applications", json={"topic_id": TOPIC, "title": "x", "stage": "full"}).json()["proposal_id"]
    assert upload(client, pid, portal_pdf(), "p.pdf").status_code == 201
    sent = client.post(f"/api/proposals/{pid}/eic", json={})
    assert sent.status_code == 200 and sent.json()["organisations"] == 3


CHAIR = FakeProvider._chair


def chair_with_estimate(values):
    def chair(self, req):
        response = CHAIR(self, req)
        body = json.loads(response.text)
        dims = req.meta["dimension_ids"]
        body["residual_risks"].append("POTENTIAL_SCORES: " + json.dumps({d: values for d in dims}))
        response.text = json.dumps(body)
        return response
    return chair


def evaluate(client, pid):
    started = client.post(f"/api/proposals/{pid}/evaluate", json={
        "profile": "fake", "confirm_public": True, "proceed_anyway": True, "acknowledge": True})
    assert started.status_code == 202, started.text
    run_id = started.json()["run_id"]
    finish(client, run_id)
    return run_id, client.get(f"/api/runs/{run_id}/result").json()


@pytest.mark.parametrize("value,expected", [(5.0, 5.0), (9.0, 5.0), (0.0, None)])
def test_eic_potential_is_weighted_capped_and_never_lower(client, monkeypatch, value, expected):
    monkeypatch.setattr(FakeProvider, "_chair", chair_with_estimate(value))
    pid = client.post("/api/applications", json={"topic_id": TOPIC, "title": "x", "stage": "full"}).json()["proposal_id"]
    upload(client, pid, portal_pdf(), "p.pdf")
    client.post(f"/api/proposals/{pid}/eic", json={})
    run_id, result = evaluate(client, pid)
    total = result["programme_result"]["total"]
    assert result["potential"]["total"] == pytest.approx(total if expected is None else expected, abs=0.01)
    assert "POTENTIAL_SCORES" not in json.dumps(result)
    for page in ("esr", "esr/audit", "report", "improve"):
        assert "POTENTIAL_SCORES" not in client.get(f"/api/runs/{run_id}/{page}").text, page


def test_horizon_potential_follows_the_horizon_total(client, monkeypatch):
    monkeypatch.setattr(FakeProvider, "_chair", chair_with_estimate(5.0))
    pid = application(client)
    client.post(f"/api/proposals/{pid}/template")
    upload(client, pid, fx.draft_docx())
    _, result = evaluate(client, pid)
    assert result["potential"]["total"] == pytest.approx(15.0)


def test_no_estimate_means_no_figure(client):
    pid = application(client)
    client.post(f"/api/proposals/{pid}/template")
    upload(client, pid, fx.draft_docx())
    _, result = evaluate(client, pid)
    assert result["potential"] is None


def test_the_estimate_ignores_unknown_criteria_and_rubbish():
    scale = {"max": 5, "step": 0.5}
    assert potential.estimate({"other": 5.0}, {"a": 3.0}, 3.0, scale, {"a": 1.0}) is None
    assert potential.estimate({"a": 4.0}, {"a": 3.0, "b": 2.0}, 5.0, scale, {"a": 1.0, "b": 1.0}) == {"total": 6.0}
    assert potential.take({"chair": {"output": {"residual_risks": ["POTENTIAL_SCORES: {oops}"]}}}) == {}
